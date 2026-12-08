"""Entity logos (G59) — keyless resolution, fetch, and an on-disk cache.

The ladder, from a source and never a guess (G61 S3-b):

1. explicit ``logo:`` frontmatter (a URL) — the user said so, stop here;
2. the first TRUSTED ``website`` source in the page's ``sources:`` (the person's, one they took, or one Cicada's own
   read confirmed — ``fact_sources.trusted``);
3. nothing: the page keeps its monogram. No ``## Links`` fallback, no saved link's site, no ``website`` claim, and no
   ``<name>.com`` guess; never for a ``person`` or a ``media`` page.

Fetching is keyless (apple-touch-icon → the homepage's ``<link rel=icon>`` →
DuckDuckGo's icon service) behind an injectable ``fetcher`` so tests never
touch the network, and is gated by ``CICADA_ALLOW_LOGO_FETCH`` (on by default,
off for the whole test suite). Results — hits *and* misses — are cached under
``$CICADA_HOME/logos/<bank>/``, **never inside a memory bank**: a logo is a
derived, disposable artifact of the outside world, not part of the user's
versioned memory.

SSRF guard (G59 round 1): every URL this module ever hands to a fetcher —
the first request for a rung *and* every redirect hop it bounces through —
passes ``_is_safe_url``: only ``http``/``https`` schemes are eligible, and the
host (a literal IP checked directly, a name resolved via an injectable
``resolver``) must not resolve to anything loopback, private (RFC1918),
link-local (incl. the ``169.254.169.254`` cloud metadata address),
unique-local/ULA, unspecified, or multicast. Redirects are never delegated to
the HTTP client's own follow-redirects — each hop is re-checked here, so a
legitimate public host cannot bounce this fetcher into an internal service.

Pillow is deliberately not a dependency. Whatever the site serves is stored
as-is with the right ``Content-Type``; ``min_dimension`` sniffs PNG/GIF/ICO/JPEG
headers directly so a 1×1 tracking pixel is rejected without a decode. Raster
formats only — an SVG is a scriptable document and this module stores nothing
it would have to sanitize, so ``_accept`` refuses ``image/svg+xml`` and any
payload that sniffs as SVG regardless of the header the site sent. The one
place an SVG becomes an icon is a saved link's own site (owner 2026-10-20):
there it is sanitised and drawn to a PNG by ``svg_raster``, and only the PNG
is stored.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import os
import re
import socket
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlparse

from loguru import logger

from api.services import oslock
from api.services import markdown_parser, net_guard, svg_raster
from api.services.auth import cicada_home

CACHE_DIR_NAME = "logos"
META_FILENAME = "meta.json"
# Sidecar for the cross-process `flock` (deliberately NOT `meta.json.lock`, so
# it can never be mistaken for one of `write_meta`'s `meta.json.<pid>.tmp`).
LOCK_FILENAME = "meta.lock"
HIT_TTL = timedelta(days=30)
#: The one place an icon is looked up when the site itself must not be contacted.
SERVICE_URL = "https://icons.duckduckgo.com/ip3/{domain}.ico"
#: A bank's site-icon namespace inside its own logo folder (G166): ``logos/<bank>/sites/``, with its
#: own ``meta.json``. Entity ids cannot contain ``/``, so a site key can never collide with an entity id
#: and ``cached_ids`` (which feeds ``/graph``'s ``has_logo``) never sees a site.
SITES_DIR = "sites"
MISS_TTL = timedelta(days=7)
MAX_BYTES = 512 * 1024
TIMEOUT_SECONDS = 4.0
MIN_PIXELS = 16
USER_AGENT = "Mozilla/5.0 (CicadaBot)"
# The page types whose own site draws a brand mark (`entity_picture.LOGO_TYPES` derives from it). Not a licence to
# guess a domain: nothing guesses one any more.
GUESSABLE_TYPES = {"company", "tool"}

# Raster formats only, deliberately. `image/svg+xml` is NOT here: an SVG is a
# document — it can carry <script>, external <image xlink:href>, and CSS — and
# `GET /entities/{id}/logo` serves these bytes straight back with their stored
# media type. Storing an attacker-chosen SVG (any site can serve one for its
# apple-touch-icon) would put arbitrary script on the logo endpoint's origin.
# There is no sanitizer here and one is not worth carrying for a favicon, so
# the answer is "don't accept the format".
_EXT_BY_TYPE = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/x-icon": "ico",
    "image/vnd.microsoft.icon": "ico",
    "image/ico": "ico",
}
_SVG_SNIFF_BYTES = 1024


@dataclass
class FetchResult:
    status: int
    body: bytes
    content_type: str
    etag: str | None = None
    location: str | None = None  # a 3xx's Location header, for manual redirect-following
    final_url: str | None = None  # the URL that answered, after the redirects `_get_safely` followed


Fetcher = Callable[[str], Awaitable[FetchResult]]
Resolver = Callable[[str], list[str]]

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 3


def fetch_allowed() -> bool:
    return os.environ.get("CICADA_ALLOW_LOGO_FETCH", "on").strip().lower() not in {"off", "0", "false"}


#: G61 S3-b — the logo RULE. Version 2: a picture is drawn from a trusted ``website`` source and never from a guess. A
#: bank's entity logos cached under an older rule (a name-guessed domain, a ``## Links`` article's site) are purged ONCE;
#: the marker ``logos/<bank>/.rule`` records the rule a bank's cache was written under. The cache is derived and
#: disposable (TODO ruling 3), so this costs a few fetches and never a fact. The ``sites/`` namespace (G166's site
#: icons) is not entity logos and is never touched.
LOGO_RULE = 2
RULE_FILENAME = ".rule"
_ruled: set[str] = set()


def logos_dir(bank: str) -> Path:
    """``$CICADA_HOME/logos/<bank>/`` — machine-global, never inside a bank. A folder made now was made under the
    current rule, so its marker is written with it; one that predates the rule has none and is purged once
    (:func:`ensure_rule`)."""
    path = cicada_home() / CACHE_DIR_NAME / (bank or "default")
    root = cicada_home() / CACHE_DIR_NAME / (bank or "default").split("/")[0]
    fresh = not root.exists()
    path.mkdir(parents=True, exist_ok=True)
    if fresh:
        try:
            (root / RULE_FILENAME).write_text(str(LOGO_RULE), encoding="utf-8")
        except OSError:
            pass
    return path


@contextlib.contextmanager
def _meta_flock(bank: str):
    """The bank's exclusive ``fcntl`` lock on ``meta.lock`` (degrading to no lock where a filesystem has none)."""
    try:
        handle = open(logos_dir(bank) / LOCK_FILENAME, "a+")
    except OSError:
        yield
        return
    with handle:
        locked = True
        try:
            oslock.flock(handle.fileno(), oslock.LOCK_EX)
        except OSError:
            locked = False
        try:
            yield
        finally:
            if locked:
                try:
                    oslock.flock(handle.fileno(), oslock.LOCK_UN)
                except OSError:
                    pass


def ensure_rule(bank: str) -> int:
    """Purge a bank's entity logos cached under an older rule, once (marker ``.rule``); a no-op afterwards and for the
    rest of the process. Returns how many cached files it removed. Deletes only the bank's own top-level logo files and
    its ``meta.json`` entries — never ``sites/``, never a page in a bank."""
    if bank in _ruled:
        return 0
    directory = logos_dir(bank)
    marker = directory / RULE_FILENAME
    try:
        current = int(marker.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        current = 0
    purged = 0
    if current < LOGO_RULE:
        keep = {META_FILENAME, LOCK_FILENAME, RULE_FILENAME}
        # Under the same cross-process lock `_record_meta_sync` takes, so a fetch finishing in another process cannot
        # write an entry between the purge and the emptied index.
        with _meta_flock(bank):
            for entry in directory.iterdir():
                if entry.is_file() and entry.name not in keep:
                    try:
                        entry.unlink()
                        purged += 1
                    except OSError:
                        pass
            try:
                write_meta(bank, {})
                marker.write_text(str(LOGO_RULE), encoding="utf-8")
            except OSError as exc:
                logger.warning(f"logo rule purge could not finish for {bank}: {type(exc).__name__}")
                return purged
        logger.info(f"logo cache for {bank} moved to rule {LOGO_RULE}: {purged} cached file(s) dropped")
    _ruled.add(bank)
    return purged


def bank_name(memory_path: Path) -> str:
    return Path(memory_path).name or "default"


# --- SSRF guard --------------------------------------------------------------


def _resolve_host(host: str) -> list[str]:
    """Default resolver: every address ``host`` resolves to, via the system
    resolver. An unresolvable host yields ``[]`` (treated as unsafe — a
    fetcher must never proceed on a host it cannot verify)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return []
    return sorted({info[4][0] for info in infos})


def _is_public_ip(ip_str: str) -> bool:
    """One rule for the whole backend (G135 R-R10): `net_guard.is_public_ip`,
    which also refuses the tailnet range this copy used to let through."""
    return net_guard.is_public_ip(ip_str)


def _is_safe_url(url: str, *, resolver: Resolver) -> bool:
    """``http``/``https`` only, and every address the host resolves to must be
    public. Checked before the first request for a rung *and* before every
    redirect hop, so neither a crafted ladder value nor a legitimate public
    host's own redirect can steer a fetch at loopback/private/link-local/ULA/
    unspecified/multicast/metadata addresses."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.hostname
    if not host:
        return False
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        return _is_public_ip(str(literal))
    addresses = resolver(host)
    return bool(addresses) and all(_is_public_ip(addr) for addr in addresses)


# --- domain resolution ------------------------------------------------------


def _host(raw: str | None) -> str | None:
    """Host of a URL, lowercased, ``www.`` stripped. None when unusable."""
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate:
        return None
    if "://" not in candidate:
        candidate = "https://" + candidate
    try:
        host = (urlparse(candidate).hostname or "").lower()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    return host or None


def _trusted_website_host(frontmatter: dict) -> str | None:
    """The host of the FIRST trusted ``website`` source, best first (``fact_sources.rank``) — and nothing else.

    A page's picture is drawn from its own site, and only from one somebody vouched for: the person's own entry, one
    they took ("Use this site"), or one Cicada's own read confirmed (``verified``). A model's proposal is not trusted
    until then (``fact_sources.trusted``), so a wrong guess draws no mark. The role is the ``website`` predicate (or an
    entry the person added with none). A walled or platform host is skipped: a profile page or a code host is not the
    entity's own mark (``site_sources.is_platform``). A hand-edited scalar (``sources: 5``) is no list of sources
    (r4-people final review, finding 2)."""
    from api.services import fact_sources, site_sources

    sources = frontmatter.get("sources")
    if not isinstance(sources, list):
        return None

    def serves(source: dict, _predicate) -> bool:
        who = str(source.get("added_by") or fact_sources.USER).strip() or fact_sources.USER
        wanted = fact_sources.same_predicate(source.get("predicate"), fact_sources.WEBSITE) or (
            not str(source.get("predicate") or "").strip() and who == fact_sources.USER)
        return wanted and str(source.get("kind") or "").strip().lower() == "url"

    # An explicit `website` entry outranks a bare one the person typed (a verified site must not lose to a link with no
    # role), then `rank` orders each group: the person's, one they took, a verified one.
    ranked = fact_sources.rank(sources, fact_sources.WEBSITE, match=serves)
    explicit = [s for s in ranked if fact_sources.same_predicate(s.get("predicate"), fact_sources.WEBSITE)]
    bare = [s for s in ranked if s not in explicit]
    for source in explicit + bare:
        if not fact_sources.trusted(source):
            continue
        ref = source.get("ref")
        if isinstance(ref, str) and ref.strip():
            host = _host(ref)
            if host and not site_sources.is_platform(host):
                return host
    return None


#: Ruling 40 (2026-10-26): a public place (a campus, a museum) draws its own site's mark too — but only once it holds a
#: trusted ``website`` source; a location never asks for a logo on its type alone. Owner 2026-10-28 (E): a project
#: likewise — its trusted website's mark, else its repository's avatar when an ORGANISATION owns the repository
#: (:func:`repo_owner`, :func:`fetch_org_avatar`); never a personal account's avatar.
SITE_ONLY_TYPES = {"location", "project"}
PROJECT_TYPE = "project"
#: A logo target that is not a domain: the GitHub organisation owning a project's repository (E). Never a DNS name, so
#: it can never collide with a domain in the cache's ``domain`` field.
REPO_TARGET = "github-org:"
GITHUB_OWNER_API = "https://api.github.com/users/{login}"
_GITHUB_HOSTS = frozenset({"github.com", "www.github.com"})
_ORG_AVATAR_HOSTS = frozenset({"api.github.com", "avatars.githubusercontent.com"})
_LOGIN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")


def _repo_login(ref) -> str | None:
    """The owner of a GitHub REPOSITORY URL (``https://github.com/<owner>/<repo>``, ``.git`` and a trailing slash
    allowed) — None for a profile, a deeper page, another host or anything that is not a URL."""
    if not isinstance(ref, str) or "://" not in ref:
        return None
    try:
        parsed = urlparse(ref.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or host not in _GITHUB_HOSTS:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) != 2 or not parts[1].removesuffix(".git"):
        return None
    from api.services import person_photo   # it imports this module

    login = parts[0]
    if login.lower() in person_photo._GITHUB_RESERVED or _LOGIN_RE.fullmatch(login) is None:
        return None
    return login


def repo_owner(frontmatter: dict) -> str | None:
    """A ``project`` page's repository owner (E): from a TRUSTED source whose role is ``repo`` (or whose kind is) — the
    person's own, one they took, one Cicada's read confirmed; never a proposal in "Confirm N links" (ruling 36 D5) —
    or from a GitHub URL the person declared in the page's ``repos:``. Whether it is an organisation is the fetch's to
    say (:func:`fetch_org_avatar`); nothing here asks anything."""
    from api.services import fact_sources

    fm = frontmatter or {}
    if str(fm.get("type") or "").strip().lower() != PROJECT_TYPE:
        return None
    sources = fm.get("sources") if isinstance(fm.get("sources"), list) else []
    repos = fm.get("repos") if isinstance(fm.get("repos"), list) else []
    # G230: the repositories a project lists (the person's link, a trusted agent's, or the hook's origin hash) — the
    # first one's owner, after a trusted source.
    linked = [str(r.get("url") or "") for r in fm.get("repositories") or [] if isinstance(r, dict)] \
        if isinstance(fm.get("repositories"), list) else []
    if not any("github.com/" in str(s.get("ref") or "") for s in sources if isinstance(s, dict)) and \
            not any("github.com/" in str(r) for r in repos) and not any("github.com/" in r for r in linked):
        return None   # the common case, decided without ranking (this runs per project on every `/graph` build)

    def serves(source: dict, _predicate) -> bool:
        repo_role = fact_sources.same_predicate(source.get("predicate"), fact_sources.KIND_REPO) or \
            str(source.get("kind") or "").strip().lower() == fact_sources.KIND_REPO
        return repo_role and fact_sources.trusted(source) and _repo_login(source.get("ref")) is not None

    for source in fact_sources.rank(sources, None, match=serves):
        return _repo_login(source.get("ref"))
    for ref in [*linked, *repos]:
        login = _repo_login(ref)
        if login:
            return login
    return None


def draws_logo(frontmatter: dict) -> bool:
    """A brand (``company``/``tool``), a public place with a trusted site of its own, or a project with a trusted site
    or a trusted repository (E). Never a person or media."""
    fm = frontmatter or {}
    kind = str(fm.get("type") or "").strip().lower()
    if kind in GUESSABLE_TYPES:
        return True
    if kind not in SITE_ONLY_TYPES:
        return False
    return _trusted_website_host(fm) is not None or (kind == PROJECT_TYPE and repo_owner(fm) is not None)


def target_for(frontmatter: dict, body: str = "") -> str | None:
    """What a page's mark is drawn from: its domain (:func:`domain_for`), else — for a project only — its repository's
    owner as ``github-org:<login>`` (E). None: the monogram."""
    domain = domain_for(frontmatter, body)
    if domain:
        return domain
    login = repo_owner(frontmatter)
    return f"{REPO_TARGET}{login}" if login else None


def domain_for(frontmatter: dict, body: str = "") -> str | None:
    """Resolve an entity page to the domain whose icon should represent it — from a source, never from a guess.

    1. an explicit ``logo:`` (the person said so);
    2. the first TRUSTED ``website`` source (:func:`_trusted_website_host`);
    3. nothing.

    Removed with G61 S3-b: the first ``## Links`` URL (an article about a company drew the article site's icon), a saved
    link's ``media.url``, a ``website`` *claim* (a model's word, unverified) and ``<name>.com`` for a single-token name
    (the "stranger's mark": a small company got a stranger's icon and an AI provider a fireworks show's). A page with no
    trusted site keeps its ring monogram (G146). A person (or a media page) never gets a logo at all: no service is sent
    a person's name (G146/G159)."""
    fm = frontmatter or {}
    if str(fm.get("type") or "").strip().lower() in ("person", "media"):
        return None
    explicit = _host(fm.get("logo") if isinstance(fm.get("logo"), str) else None)
    if explicit:
        return explicit
    return _trusted_website_host(fm)


# --- image sniffing ---------------------------------------------------------


#: A logo at least this many pixels on its smaller side ends the ladder; below it the ladder keeps looking for a larger
#: one (the app draws a 26 pt mark, 52 px on a Retina screen — a 16 or 32 px favicon is visibly soft there).
GOOD_PIXELS = 64
#: An `og:image` is a logo candidate only when it is this close to square: a share banner (1200×630) never is.
MAX_ASPECT = 1.25


def dimensions(data: bytes) -> tuple[int, int] | None:
    """``(width, height)`` read straight from a PNG, GIF, ICO (its first directory entry; a 0 byte means 256) or JPEG
    header — never decoded. None for a format not sniffed here (WebP)."""
    if len(data) < 8:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if data[:4] == b"\x00\x00\x01\x00":
        return (data[6] or 256), (data[7] or 256)
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[i + 5:i + 9])
                return width, height
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def min_dimension(data: bytes) -> int | None:
    """Smaller of width/height, read straight from the header (:func:`dimensions`).

    Returns None for a format we don't sniff (WEBP) — "unknown" means
    "accept", because refusing a perfectly good mark would be worse than
    letting a rare oddity through. (SVG never reaches here: ``_accept``
    refuses the format outright, header *and* sniffed body.)
    """
    size = dimensions(data)
    return min(size) if size is not None else None


def _side(data: bytes) -> int:
    """The smaller side, for comparing candidates; an unreadable size (WebP) counts as ``MIN_PIXELS``."""
    smallest = min_dimension(data)
    return smallest if smallest is not None else MIN_PIXELS


def _squareish(data: bytes) -> bool:
    size = dimensions(data)
    return size is not None and min(size) > 0 and max(size) / min(size) <= MAX_ASPECT


_META_RE = re.compile(rb"<meta\b([^<>]*)>", re.IGNORECASE)
MAX_META_TAGS = 128


def og_image(html: bytes, page_url: str) -> str | None:
    """The homepage's ``og:image`` (or ``og:image:secure_url``), resolved against the page and https only — one linear
    scan of ``<meta>`` tags, the same shape as ``_icon_tags`` (never the quadratic ``HTMLParser``)."""
    for count, match in enumerate(_META_RE.finditer(html[:MAX_BYTES])):
        if count >= MAX_META_TAGS:
            break
        attrs = _tag_attrs(match.group(1))
        if (attrs.get("property") or attrs.get("name") or "").strip().lower() not in ("og:image",
                                                                                      "og:image:secure_url"):
            continue
        content = attrs.get("content", "").strip()
        if not content or content.lower().startswith("data:"):
            continue
        try:
            url = urljoin(page_url, content)
        except ValueError:
            continue
        if _plain_https(url):
            return url
    return None


def ext_for(content_type: str) -> str | None:
    return _EXT_BY_TYPE.get((content_type or "").split(";", 1)[0].strip().lower())


# --- fetching ---------------------------------------------------------------


async def _http_get(url: str, *, transport=None) -> FetchResult:
    """Default fetcher: bounded, keyless, a single hop.

    Redirects are deliberately NOT followed here (``follow_redirects=False``)
    — a 3xx is surfaced via ``location`` and followed by the shared,
    safety-checked loop in ``fetch_logo`` instead, so a redirect target gets
    exactly the same host check as the first request.
    """
    import httpx

    # Streamed and cut at MAX_BYTES + 1 (Sources v3, 2026-10-19): the ToS rail is "≤ 512 KB read", so an oversize body
    # is never pulled in whole only to be refused; one byte over is enough for `_accept` to say no. The cap is on the
    # RAW bytes off the wire (`aiter_raw`) with `Accept-Encoding: identity` asked, so a compressed bomb can never
    # inflate before the cut — a server that compresses anyway sends bytes no image check accepts. A fresh client per
    # hop carries no cookie from anywhere. `transport` is for tests (`httpx.MockTransport`).
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    async with httpx.AsyncClient(follow_redirects=False, timeout=TIMEOUT_SECONDS, transport=transport) as client:
        async with client.stream("GET", url, headers=headers) as resp:
            chunks, size = [], 0
            async for chunk in resp.aiter_raw():
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_BYTES:
                    break
            body = b"".join(chunks)[: MAX_BYTES + 1]
            return FetchResult(
                status=resp.status_code,
                body=body,
                content_type=resp.headers.get("content-type", ""),
                etag=resp.headers.get("etag"),
                location=resp.headers.get("location"),
            )


def looks_like_svg(data: bytes) -> bool:
    """True when the payload is (or opens as) an SVG/XML document.

    The ``Content-Type`` is attacker-controlled, so a refusal keyed only on the
    header is trivially bypassed by serving SVG bytes as ``image/png``. Sniff
    the head of the body too: an SVG starts with ``<svg``, or with an XML
    prolog / doctype / comment that leads to one.
    """
    head = data[:_SVG_SNIFF_BYTES].lstrip(b"\xef\xbb\xbf").lstrip()
    if not head.startswith(b"<"):
        return False
    return b"<svg" in head.lower()


def _accept(result: FetchResult) -> tuple[bytes, str, str | None] | None:
    if result.status != 200 or not result.body:
        return None
    if len(result.body) > MAX_BYTES:
        return None
    ext = ext_for(result.content_type)
    if ext is None:  # includes image/svg+xml — see _EXT_BY_TYPE
        return None
    if looks_like_svg(result.body):
        logger.debug("logo refused: SVG payload behind a raster content-type")
        return None
    smallest = min_dimension(result.body)
    if smallest is not None and smallest < MIN_PIXELS:
        return None
    return result.body, ext, result.etag


async def _get_safely(url: str, *, fetcher: Fetcher, resolver: Resolver) -> FetchResult | None:
    """One logical GET: validates ``url`` (and every redirect hop, up to
    ``MAX_REDIRECTS``) against the SSRF host policy before ever calling
    ``fetcher``. Returns None for an unsafe URL, a fetcher error, or a
    redirect chain that runs too long — never raises."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if not _is_safe_url(current, resolver=resolver):
            logger.debug(f"logo fetch refused unsafe URL: {current}")
            return None
        try:
            result = await fetcher(current)
        except Exception as exc:  # a dead host must never raise into the caller
            logger.debug(f"logo fetch failed for {current}: {type(exc).__name__}: {exc}")
            return None
        if result.status in _REDIRECT_STATUSES and result.location:
            current = urljoin(current, result.location)
            continue
        result.final_url = current
        return result
    logger.debug(f"logo fetch for {url} exceeded {MAX_REDIRECTS} redirects")
    return None


async def fetch_via_icon_service(
    domain: str, *, fetcher: Fetcher | None = None, resolver: Resolver | None = None
) -> tuple[bytes, str, str | None] | None:
    """The last rung on its own: one GET of the icon service for ``domain``, then the
    same accept rules as any logo (a 404 placeholder is a miss; an SVG or an
    oversize file is refused). ``fetch_logo`` and the walled-site icons share
    this one URL builder — the service is the ONLY thing a walled site's icon
    ever asks (R-RW4: the site itself is never contacted)."""
    if fetcher is None:
        if not fetch_allowed():
            return None
        fetcher = _http_get
    resolver = resolver or _resolve_host
    result = await _get_safely(SERVICE_URL.format(domain=domain), fetcher=fetcher, resolver=resolver)
    return _accept(result) if result is not None else None


async def fetch_site_icon(
    domain: str, *, fetcher: Fetcher | None = None, resolver: Resolver | None = None
) -> tuple[bytes, str, str | None] | None:
    """A site's icon from the icon service, retrying once with ``www.`` prepended
    when the bare domain has none (the service answers 404 for a bare
    ``instagram.com`` and 200 for the ``www.`` form). Both requests go to the
    service only; the miss is the caller's to cache once both fail."""
    got = await fetch_via_icon_service(domain, fetcher=fetcher, resolver=resolver)
    if got is None and not domain.startswith("www."):
        got = await fetch_via_icon_service("www." + domain, fetcher=fetcher, resolver=resolver)
    return got


async def fetch_logo(
    domain: str, *, fetcher: Fetcher | None = None, resolver: Resolver | None = None
) -> tuple[bytes, str, str | None] | None:
    """Try the rungs in order and keep the largest mark. Returns ``(body, ext, etag)`` or None.

    The site's ``/apple-touch-icon.png``; then the homepage's declared icons, largest first (at most
    ``MAX_DECLARED_ICONS`` asked); then — only when nothing so far reaches ``GOOD_PIXELS`` — the homepage's ``og:image``
    when it is a square raster; then the icon service. The first mark of at least ``GOOD_PIXELS`` stops the ladder;
    otherwise the largest found wins (vision item 2, 2026-10-28: a 16 px favicon was kept while the site declared a
    192 px icon a tag later). Every candidate comes from the trusted domain's own homepage — never a guessed one.

    An injected ``fetcher`` always runs (the caller supplied the mechanism, so
    there is nothing left to gate); the default HTTP one is gated by
    ``CICADA_ALLOW_LOGO_FETCH``. Every request this makes — the first hop of
    each rung and any redirect it follows — passes the SSRF host check in
    ``_get_safely``/``_is_safe_url``; an injected ``resolver`` lets tests
    simulate DNS without touching the network.

    A login-walled host (``reading_hosts.is_walled``, R-RW4) is never contacted:
    its first two rungs (its own ``apple-touch-icon`` and homepage) are skipped
    and only the icon service is asked.
    """
    if fetcher is None:
        if not fetch_allowed():
            return None
        fetcher = _http_get
    resolver = resolver or _resolve_host

    from api.services import reading_hosts

    best: tuple[bytes, str, str | None] | None = None

    def keep(found: tuple[bytes, str, str | None] | None) -> bool:
        """Keep ``found`` when it is larger than what is held; True once the held mark is good enough to stop."""
        nonlocal best
        if found is not None and (best is None or _side(found[0]) > _side(best[0])):
            best = found
        return best is not None and _side(best[0]) >= GOOD_PIXELS

    if not reading_hosts.is_walled(f"https://{domain}/"):
        homepage = f"https://{domain}/"
        result = await _get_safely(f"https://{domain}/apple-touch-icon.png", fetcher=fetcher, resolver=resolver)
        if keep(_accept(result) if result is not None else None):
            return best

        page = await _get_safely(homepage, fetcher=fetcher, resolver=resolver)
        if page is not None and page.status == 200 and page.body:
            base = page.final_url or homepage
            # The homepage's declared icons, largest first (the own-site discovery's ranking): a site that declares a
            # 192 px icon beside a 16 px favicon is drawn from the 192 px one, not from whichever tag came first.
            declared = await asyncio.to_thread(declared_icons, page.body, base)
            asked = 0
            for link in declared:
                if asked >= MAX_DECLARED_ICONS:
                    break
                if best is not None and link.size is not None and link.size <= _side(best[0]):
                    continue
                if link.url.startswith("data:"):
                    if keep(_decode_data_icon(link.url)):
                        return best
                    continue
                asked += 1
                result = await _get_safely(link.url, fetcher=fetcher, resolver=resolver)
                if keep(_accept(result) if result is not None else None):
                    return best
            # Nothing declared reached GOOD_PIXELS: the page's own share image, only when it is a square mark (a
            # banner is never a logo) — vision item 2, 2026-10-28.
            image = og_image(page.body, base)
            if image:
                result = await _get_safely(image, fetcher=fetcher, resolver=resolver)
                found = _accept(result) if result is not None else None
                if found is not None and _squareish(found[0]) and keep(found):
                    return best

    keep(await fetch_via_icon_service(domain, fetcher=fetcher, resolver=resolver))
    return best


def _pinned(fetcher: Fetcher, hosts: frozenset[str]) -> Fetcher:
    """``fetcher`` restricted to ``https`` on ``hosts``: any other URL — a first request or a redirect hop — answers
    nothing, so a hop off the provider is a miss, never a fetch."""
    async def get(url: str) -> FetchResult:
        try:
            parsed = urlparse(url)
            host = (parsed.hostname or "").lower()
        except ValueError:
            host, parsed = "", None
        if parsed is None or parsed.scheme != "https" or host not in hosts or parsed.username or parsed.password \
                or parsed.port not in (None, 443):
            return FetchResult(status=0, body=b"", content_type="")
        return await fetcher(url)

    return get


async def fetch_org_avatar(
    login: str, *, fetcher: Fetcher | None = None, resolver: Resolver | None = None
) -> tuple[bytes, str, str | None] | None:
    """A project's repository-owner mark (owner 2026-10-28, E): GitHub's public account record says whether ``login``
    is an ``Organization``; only then is its avatar asked — a personal account's never is. Two requests, each on the
    ToS rail (4 s, ≤ 512 KB, no cookies, every hop SSRF-checked through `net_guard`'s address rule and pinned to
    GitHub's own API and avatar hosts). Only the login is sent, which the repository's URL already names."""
    if fetcher is None:
        if not fetch_allowed():
            return None
        fetcher = _http_get
    resolver = resolver or _resolve_host
    if _LOGIN_RE.fullmatch(login or "") is None:
        return None
    pinned = _pinned(fetcher, _ORG_AVATAR_HOSTS)
    record = await _get_safely(GITHUB_OWNER_API.format(login=login), fetcher=pinned, resolver=resolver)
    if record is None or record.status != 200 or not record.body or len(record.body) > MAX_BYTES:
        return None
    try:
        data = json.loads(record.body)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("type") != "Organization" \
            or str(data.get("login") or "").lower() != login.lower():
        return None
    avatar = str(data.get("avatar_url") or "")
    try:
        if (urlparse(avatar).hostname or "").lower() != "avatars.githubusercontent.com":
            return None
    except ValueError:
        return None
    avatar += ("&" if "?" in avatar else "?") + "s=256"
    result = await _get_safely(avatar, fetcher=pinned, resolver=resolver)
    return _accept(result) if result is not None else None


# --- cache ------------------------------------------------------------------


def meta_path(bank: str) -> Path:
    """This bank's logo index, **without creating anything**.

    ``logos_dir`` mkdirs; this doesn't, because ``sync_service.components``
    stats it on every version poll (~1/s) and must not conjure a cache
    directory for a bank that has never had a logo fetched. Honours the same
    ``$CICADA_HOME`` override ``auth.cicada_home`` uses.
    """
    raw = os.environ.get("CICADA_HOME") or str(Path.home() / ".cicada")
    return Path(raw).expanduser() / CACHE_DIR_NAME / (bank or "default") / META_FILENAME


def read_meta(bank: str) -> dict:
    try:
        data = json.loads(meta_path(bank).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_meta(bank: str, meta: dict) -> None:
    """Replace the index atomically (tmp + ``os.replace``).

    Callers inside this process are serialised by ``_lock("meta")``; the atomic
    rename is for the cross-process case (the CLI sleep cycle and the running
    API server share one cache), so a concurrent reader never sees a half-
    written file.
    """
    path = logos_dir(bank) / META_FILENAME  # mkdirs; the write needs the dir
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.warning(f"Could not write logo meta for {bank}: {type(exc).__name__}: {exc}")
        try:
            tmp.unlink()
        except OSError:
            pass


def is_fresh(entry: dict, *, now: datetime | None = None) -> bool:
    """A hit is good for 30 days, a miss for 7 — a brand mark changes rarely,
    but a site that had no icon last week might have one now."""
    fetched = _fetched_at(entry)
    if fetched is None:
        return False
    ttl = MISS_TTL if (entry or {}).get("miss") else HIT_TTL
    return (now or datetime.now(timezone.utc)) - fetched < ttl


def _fetched_at(entry: dict) -> datetime | None:
    """The entry's ``fetched_at`` as an aware datetime, or None if unusable."""
    raw = (entry or {}).get("fetched_at")
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def expiry_state(bank: str, *, now: datetime | None = None) -> tuple[int, float | None]:
    """``(entries past their TTL, epoch of the next expiry)`` for this index.

    Nothing on disk changes when an entry merely *ages* past its TTL, so a
    version component built from ``meta.json``'s mtime alone cannot see it —
    and ``/graph``'s ``has_logo`` (which is computed from
    :func:`cached_ids`, i.e. from :func:`is_fresh` at read time) silently
    flips true→false behind an ETag that never moved. The first number moves
    on every expiry, giving ``sync_service`` something to fold in; the second
    says when it will next move, so the scan runs once per expiry rather than
    once per poll.
    """
    now = now or datetime.now(timezone.utc)
    expired = 0
    soonest: float | None = None
    for entry in read_meta(bank).values():
        if not isinstance(entry, dict):
            continue
        fetched = _fetched_at(entry)
        if fetched is None:
            expired += 1  # an unusable stamp is never fresh
            continue
        due = fetched + (MISS_TTL if entry.get("miss") else HIT_TTL)
        if due <= now:
            expired += 1
        elif soonest is None or due.timestamp() < soonest:
            soonest = due.timestamp()
    return expired, soonest


def page_edited_since_fetch(entity_file: Path, entry: dict) -> bool:
    """True when the entity page was written after its logo was cached.

    The logo domain is *resolved from the page* (``logo:``, a ``sources:``
    URL, the first ``## Links`` URL, ``media.url``, a ``website`` claim). Edit
    any of those and a 30-day-fresh cache entry kept serving the old brand.
    An mtime compare answers it without a parse, let alone a fetch — so
    ``/graph`` (which only reads the index) still touches no network.
    """
    try:
        mtime = entity_file.stat().st_mtime
    except OSError:
        return False  # no page to have been edited
    fetched = _fetched_at(entry)
    if fetched is None:
        return True
    return mtime > fetched.timestamp()


def cached_path(bank: str, entity_id: str) -> Path | None:
    """The cached logo file for this entity, if there is a fresh hit on disk."""
    entry = read_meta(bank).get(entity_id)
    if not entry or entry.get("miss") or not is_fresh(entry):
        return None
    ext = entry.get("ext")
    if not ext:
        return None
    path = logos_dir(bank) / f"{entity_id}.{ext}"
    return path if path.exists() else None


def cached_ids(bank: str) -> set[str]:
    """Every entity id with a fresh cached logo. Read-only, no network — this
    is what ``GET /graph`` uses to fill ``has_logo``."""
    ensure_rule(bank)
    meta = read_meta(bank)
    directory = logos_dir(bank)
    return {
        eid for eid, entry in meta.items()
        if isinstance(entry, dict) and not entry.get("miss") and is_fresh(entry)
        and entry.get("ext") and (directory / f"{eid}.{entry['ext']}").exists()
    }


def missed_ids(bank: str) -> dict[str, float]:
    """Every entity id with a FRESH recorded miss, mapped to when it was recorded (epoch seconds). Read-only, no
    network — the picture precedence's logo rung is "cached, or not yet known to miss" (G146 plan R-PE9), and a page
    edited after its miss is re-resolved exactly as `page_edited_since_fetch` re-resolves it for the logo endpoint."""
    ensure_rule(bank)
    out: dict[str, float] = {}
    for eid, entry in read_meta(bank).items():
        if isinstance(entry, dict) and entry.get("miss") and is_fresh(entry):
            fetched = _fetched_at(entry)
            if fetched is not None:
                out[eid] = fetched.timestamp()
    return out


# --- concurrency -------------------------------------------------------------
#
# `_lock("meta")` serialises the read-modify-write of a bank's `meta.json` so
# a fetch that finishes second can't drop the entry the first one wrote — its
# image would sit on disk unreferenced, silently re-fetched next request while
# `has_logo` flickers. (Within one loop the read and the write are adjacent, so
# the window opens when a second loop or a second process — the CLI sleep cycle
# beside the running server — writes the same index; that case is closed by the
# `fcntl` lock in `_record_meta_sync`, with `write_meta`'s atomic rename keeping
# concurrent *readers* from ever seeing a half-written file.)
#
# `_lock(f"entity:{bank}/{id}")` makes two concurrent requests for the same
# entity run the three-rung fetch ladder once: the loser waits and then finds a
# fresh cache entry. (The inbox row and the detail card for one entity render
# together, so this is the common case, not a corner one.)
#
# Locks are cached per running loop rather than created at import: an
# `asyncio.Lock` binds to the first loop that contends on it, and this process
# runs more than one loop over its life (the CLI sleep cycle, and every
# `asyncio.run` in the test suite). The cache is dropped wholesale when the
# running loop changes, so it holds a strong reference to at most one loop and
# never grows without bound.
_locks: dict[str, asyncio.Lock] = {}
_lock_loop: asyncio.AbstractEventLoop | None = None


def _lock(name: str) -> asyncio.Lock:
    global _lock_loop
    loop = asyncio.get_running_loop()
    if loop is not _lock_loop:
        _lock_loop = loop
        _locks.clear()
    lock = _locks.get(name)
    if lock is None:
        lock = _locks[name] = asyncio.Lock()
    return lock


async def ensure_logo(memory_path: Path, entity_id: str, *, fetcher: Fetcher | None = None) -> Path | None:
    """Resolve → cache-check → fetch → store. Returns the file, or None for a
    page with no resolvable domain, a fetch miss, or a gated-off fetch."""
    memory_path = Path(memory_path)
    bank = bank_name(memory_path)
    async with _lock(f"entity:{bank}/{entity_id}"):
        return await _ensure_logo_locked(memory_path, bank, entity_id, fetcher=fetcher)


async def _ensure_logo_locked(
    memory_path: Path, bank: str, entity_id: str, *, fetcher: Fetcher | None = None
) -> Path | None:
    entity_file = memory_path / "entities" / f"{entity_id}.md"
    ensure_rule(bank)
    entry = read_meta(bank).get(entity_id)
    cached_ok = bool(entry) and is_fresh(entry)
    # A favicon-sized mark cached by an older ladder is asked once more by this one (vision item 2, 2026-10-28); a
    # good one is stamped once, so the steady state reads nothing more than before.
    small = None
    if cached_ok and not entry.get("miss") and int(entry.get("ladder") or 1) < LOGO_LADDER \
            and (fetcher is not None or fetch_allowed()):
        side = _cached_side(bank, entity_id, entry)
        if side is not None and side < GOOD_PIXELS:
            small = side
        elif side is not None:
            entry = {**entry, "ladder": LOGO_LADDER}
            await _record_meta(bank, entity_id, entry)
    # An edit to the page can change which domain this entity resolves to, so a
    # fresh entry is only good while the page is older than it.
    if cached_ok and small is None and not page_edited_since_fetch(entity_file, entry):
        return cached_path(bank, entity_id)

    if not entity_file.exists():
        return None
    try:
        parsed = markdown_parser.parse(entity_file)
    except Exception:
        # Unreadable page: keep serving whatever is already cached.
        return cached_path(bank, entity_id) if cached_ok else None

    # A domain, or a project's repository owner (`github-org:<login>`, E) — the cache's `domain` field holds either.
    domain = target_for(parsed.frontmatter or {}, parsed.body or "")

    # The page changed since the last fetch, but re-resolving may still land on
    # the SAME domain (Sleep bumping `last_referenced`/`version` every cycle,
    # say) — that's an unrelated edit, not a rebrand. Refresh the fetch stamp
    # so the mtime compare settles and skip the network ladder entirely,
    # instead of re-running it for every active entity on every Sleep cycle.
    if cached_ok and small is None and domain == entry.get("domain"):
        await _record_meta(
            bank, entity_id, {**entry, "fetched_at": datetime.now(timezone.utc).isoformat()},
        )
        return cached_path(bank, entity_id)

    if not domain:
        # No domain resolves (no trusted website source, or the page is not a brand): a cached mark is a mark drawn
        # from something that is no longer there — a stranger's, once a name guess put it there — so it goes, and the
        # miss is recorded (G61 S3-b). The page keeps its monogram until it has a site somebody vouched for.
        if entry and not entry.get("miss"):
            for old in (logos_dir(bank).glob(f"{entity_id}.*")):
                try:
                    old.unlink()
                except OSError:
                    pass
        if not (entry and entry.get("miss") and cached_ok):
            await _record_meta(
                bank, entity_id,
                {"fetched_at": datetime.now(timezone.utc).isoformat(), "domain": None, "miss": True, "etag": None,
                 "ext": None},
            )
        return None

    if fetcher is None and not fetch_allowed():
        # Not a miss: we never asked. Caching one would suppress the real fetch
        # for a week once the gate is turned back on. A page edit alone must not
        # cost the user the logo they already have, so keep serving the cache.
        return cached_path(bank, entity_id) if cached_ok else None

    if domain.startswith(REPO_TARGET):
        result = await fetch_org_avatar(domain[len(REPO_TARGET):], fetcher=fetcher)
    else:
        result = await fetch_logo(domain, fetcher=fetcher)
    now = datetime.now(timezone.utc).isoformat()
    if small is not None and domain == entry.get("domain") and (result is None or _side(result[0]) <= small):
        # The new ladder found nothing larger: the mark we have stays, stamped so it is not asked again.
        await _record_meta(bank, entity_id, {**entry, "fetched_at": now, "ladder": LOGO_LADDER})
        return cached_path(bank, entity_id)

    if result is None:
        if cached_ok and not (entry or {}).get("miss"):
            # This was a re-validation (the page changed), not a first fetch: a
            # site being down for a minute must not cost the user a mark we
            # already have. Keep the entry and retry when its own TTL expires.
            logger.debug(f"logo re-validation for {entity_id} failed; keeping the cached mark")
            return cached_path(bank, entity_id)
        await _record_meta(
            bank, entity_id,
            {"fetched_at": now, "domain": domain, "miss": True, "etag": None, "ext": None},
        )
        return None

    body, ext, etag = result
    path = logos_dir(bank) / f"{entity_id}.{ext}"
    try:
        path.write_bytes(body)
    except OSError as exc:
        logger.warning(f"Could not cache logo for {entity_id}: {type(exc).__name__}: {exc}")
        return None
    for stale in logos_dir(bank).glob(f"{entity_id}.*"):
        if stale != path and stale.suffix.lstrip(".") in _EXT_BY_TYPE.values():
            stale.unlink(missing_ok=True)   # a mark replaced in another format leaves no orphan behind
    await _record_meta(
        bank, entity_id,
        {"fetched_at": now, "domain": domain, "miss": False, "etag": etag, "ext": ext, "ladder": LOGO_LADDER},
    )
    return path


#: The fetch ladder's version, stamped on every hit. 2 (2026-10-28): the largest declared icon and a square og:image.
#: A hit cached by an older ladder whose mark is under ``GOOD_PIXELS`` is asked once more; anything else stays.
LOGO_LADDER = 2


def _cached_side(bank: str, entity_id: str, entry: dict) -> int | None:
    """The cached mark's smaller side, read from its header alone; None when there is no file."""
    ext = entry.get("ext")
    if not ext:
        return None
    try:
        with open(logos_dir(bank) / f"{entity_id}.{ext}", "rb") as fh:
            return _side(fh.read(HEADER_BYTES))
    except OSError:
        return None


#: Enough of a cached mark to read its size (a JPEG's SOF marker sits after its metadata segments).
HEADER_BYTES = 64 * 1024


def _record_meta_sync(bank: str, entity_id: str, entry: dict) -> None:
    """Read-modify-write one entry under an exclusive ``fcntl`` file lock.

    ``_lock("meta")`` only serialises coroutines in THIS process, and
    ``write_meta``'s tmp+``os.replace`` only buys atomicity — neither makes the
    read-modify-write merge-safe across processes. The CLI sleep cycle warms
    logos beside a running API server, and without this both would load their
    own copy of the index and the second ``os.replace`` would silently drop the
    first's entry (its image left on disk, unreferenced, ``has_logo`` flickering
    until something re-fetched it). ``flock`` on a sidecar lock file closes that
    window; the lock is released with the ``with`` block, and a filesystem that
    cannot lock degrades to the previous behavior rather than failing the fetch.
    """
    lock_path = logos_dir(bank) / LOCK_FILENAME
    try:
        handle = open(lock_path, "a+")
    except OSError as exc:
        logger.warning(f"logo meta lock unavailable for {bank}: {type(exc).__name__}: {exc}")
        meta = read_meta(bank)
        meta[entity_id] = entry
        write_meta(bank, meta)
        return
    with handle:
        locked = True
        try:
            oslock.flock(handle.fileno(), oslock.LOCK_EX)
        except OSError as exc:  # e.g. a filesystem without flock support
            locked = False
            logger.debug(f"flock unsupported for {lock_path}: {type(exc).__name__}: {exc}")
        try:
            meta = read_meta(bank)
            meta[entity_id] = entry
            write_meta(bank, meta)
        finally:
            if locked:
                try:
                    oslock.flock(handle.fileno(), oslock.LOCK_UN)
                except OSError:
                    pass


async def _record_meta(bank: str, entity_id: str, entry: dict) -> None:
    """Read-modify-write one entry under ``_lock("meta")`` + a file lock.

    The re-read *inside* the lock is the point: the copy this coroutine loaded
    before its ``await``ed fetch is stale by now. The blocking file lock runs
    off the event loop so a second process holding it can't stall the server.
    """
    async with _lock("meta"):
        await asyncio.to_thread(_record_meta_sync, bank, entity_id, entry)


async def warm_logos(memory_path: Path, *, limit: int = 50, fetcher: Fetcher | None = None) -> int:
    """Sleep tail step: fetch missing logos for the busiest company/tool pages
    so the common ones are ready before the user ever opens them.

    Bounded by ``limit`` and never raises — a cycle must not fail because a
    CDN was down.
    """
    from api.services import bank_index

    memory_path = Path(memory_path)
    if fetcher is None and not fetch_allowed():
        return 0
    ensure_rule(bank_name(memory_path))

    candidates: list[tuple[int, str]] = []
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter or {}
        if not draws_logo(fm):
            continue
        related = fm.get("related") or []
        candidates.append((len(related) if isinstance(related, list) else 0, f.stem))
    # Highest degree first; the id breaks ties so a warm run is deterministic.
    candidates.sort(key=lambda pair: (-pair[0], pair[1]))

    warmed = 0
    for _, entity_id in candidates[:limit]:
        try:
            if await ensure_logo(memory_path, entity_id, fetcher=fetcher) is not None:
                warmed += 1
        except Exception as exc:
            logger.debug(f"warm_logos: {entity_id} failed: {type(exc).__name__}: {exc}")
    return warmed


# --- site icons (G166) --------------------------------------------------------------------------------------


def site_bank(bank: str) -> str:
    """The cache namespace of a bank's site icons: ``<bank>/sites`` — the same helpers
    (``logos_dir``, ``read_meta``, ``_record_meta``, the flock, the TTLs) run over it."""
    return f"{bank or 'default'}/{SITES_DIR}"


async def ensure_site_icon(
    memory_path: Path, site: str, domain: str, *, fetcher: Fetcher | None = None
) -> Path | None:
    """Resolve -> cache-check -> ONE icon-service lookup (with the ``www.`` retry) -> store.

    ``site`` is the key (``reading_hosts.site_of``) the cache is filed under;
    ``domain`` is the name the icon service is told (``reading_hosts.icon_host``).
    The site itself is never contacted. Gated by ``CICADA_ALLOW_LOGO_FETCH``
    exactly as ``ensure_logo`` is, and never caches a "never asked" as a miss.
    A hit lasts 30 days, a miss 7."""
    bank = site_bank(bank_name(Path(memory_path)))
    async with _lock(f"site:{bank}/{site}"):
        entry = read_meta(bank).get(site)
        cached_ok = bool(entry) and is_fresh(entry)
        if cached_ok:
            return cached_path(bank, site)
        if fetcher is None and not fetch_allowed():
            return None
        result = await fetch_site_icon(domain, fetcher=fetcher)
        now = datetime.now(timezone.utc).isoformat()
        if result is None:
            await _record_meta(bank, site, {"fetched_at": now, "domain": domain, "miss": True, "etag": None, "ext": None})
            return None
        body, ext, etag = result
        path = logos_dir(bank) / f"{site}.{ext}"
        try:
            path.write_bytes(body)
        except OSError as exc:
            logger.warning(f"Could not cache a site icon: {type(exc).__name__}: {exc}")
            return None
        await _record_meta(bank, site, {"fetched_at": now, "domain": domain, "miss": False, "etag": etag, "ext": ext})
        return path



# --- a saved link's own site (owner ruling 2026-10-19; discovery amended 2026-10-20) ---------------------------------
#
# The owner, 2026-10-19: a saved link's row shows the site's own icon, asked of the site itself — never through a
# third-party service (the icon service is never told what the person saved) — only when the app asks for a list the
# person opened (never from Sleep, never a whole bank), the registrable domain of the saved link's own URL only, through
# the SSRF guard and the ToS rail, behind `CICADA_ALLOW_LOGO_FETCH`, cached outside every bank with misses cached too;
# a failure is a monogram, never an error.
#
# Amended (owner 2026-10-20: "when I open the website I can clearly see a favicon in the Chrome tab"): the two fixed
# paths alone missed every site that declares its icon in its HTML at another path, on a CDN, or behind a same-site
# redirect. Discovery now goes the way a browser does: the homepage (its redirects on the same registrable domain, e.g.
# → www, or — marks-2, 2026-10-20 — to the public, non-walled domain a renamed site moved to, which then counts as the
# site for the rest of the discovery), its `<link rel>` icon declarations (icon, shortcut icon, apple-touch-icon; sizes; light/dark `media`), relative hrefs
# resolved against the page's final URL (or its `<base href>`), the best raster first, then the two fixed paths. A URL
# the page itself declares may live on another host (a CDN) — https only, through the SSRF guard, its redirects kept on
# that host's or the site's registrable domain, and accepted only when the content-type says image AND the bytes sniff
# as a raster. The whole discovery has one 4 s budget per site; every response is cut at 512 KB.
#
# SVG is drawn, safely (owner 2026-10-20: "yes, we should draw the SVG icon safely"): only when no raster answered, the
# page's declared SVG icons (≤ 2; served, or `data:image/svg+xml`) are fetched under the same rules, capped at 64 KB,
# sanitised by `svg_raster` (strict expat with every DTD refused, an allow-list of shapes/paths/gradients/transforms) and
# drawn to a 64×64 PNG in a locked-down child process (no new file descriptors, CPU and wall-clock caps). Only that PNG
# is cached and served; SVG bytes never are. A `data:` raster icon is decoded only when it is base64 raster
# (PNG/ICO/GIF/JPEG/WebP), its decoded size capped and its bytes sniffed like any download.

#: The cache namespace: `logos/<bank>/sites/own/` — beside, never mixed with, the icon-service icons in `sites/`, so a miss
#: on one path never hides the other.
OWN_SITE_DIR = "own"
OWN_SITE_PATHS = ("/apple-touch-icon.png", "/favicon.ico")
#: The discovery's version, stamped on every own-site cache entry. A miss recorded by an older discovery (the two fixed
#: paths of 2026-10-19; v3 refused a homepage that moved to another domain) — or one with no `v` at all — is asked once
#: more with this one; hits stay. v4 (marks-2, 2026-10-20): a homepage's redirect to the domain the site moved to.
OWN_SITE_DISCOVERY = 4
#: The whole discovery for one site — homepage, declared icons, fixed paths — fits in this many seconds (the ToS rail).
OWN_SITE_BUDGET_SECONDS = TIMEOUT_SECONDS
#: At most this many declared icons are asked, best first, before the fixed paths.
MAX_DECLARED_ICONS = 3
#: At most this many declared SVG icons are asked — only after every raster missed (owner 2026-10-20).
MAX_DECLARED_SVGS = 2
_ICON_RELS = {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"}
#: A site that says no: a miss at once, the next path never tried, nothing retried with other headers (the ToS rail).
_BLOCK_STATUSES = {401, 403, 407, 451}
_MAGIC_EXT = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\x00\x00\x01\x00", "ico"), (b"GIF8", "gif"), (b"\xff\xd8\xff", "jpg"))
#: A response that says it is a document is never an icon, whatever its bytes say.
_DOCUMENT_TYPES = ("text/html", "application/xhtml", "image/svg", "text/xml", "application/xml")
_RASTER_DATA_TYPES = {"image/png", "image/x-icon", "image/vnd.microsoft.icon", "image/ico", "image/gif", "image/jpeg",
                      "image/jpg", "image/webp"}


def own_site_bank(bank: str) -> str:
    return f"{site_bank(bank)}/{OWN_SITE_DIR}"


def own_site_domain(url: str) -> str | None:
    """The one name a saved link's own icon is asked of, and cached under: the link's own host, ``www.`` stripped
    (`reading_hosts.mark_key` — a subdomain is asked for ITS icon, as a browser tab does; owner 2026-11-23), when its
    registrable domain is a public-looking domain and not a login-walled family — else None (the row keeps its
    bundled family mark or its monogram, and nothing is asked). A subdomain with no icon of its own falls back to its
    registrable domain's (`fetch_own_site_icon`)."""
    from api.services import reading_hosts

    site = reading_hosts.site_of(url or "")
    if not site or "." not in site or not reading_hosts.valid_site_key(site):
        return None
    if reading_hosts.is_walled(f"https://{site}/") or not reading_hosts.is_public_name(site):
        return None
    host = reading_hosts.mark_key(url or "") or site
    return host if reading_hosts.is_public_name(host) else None


def _sniff_ext(body: bytes) -> str | None:
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "webp"
    return next((e for magic, e in _MAGIC_EXT if body.startswith(magic)), None)


def _raster(body: bytes, content_type: str, etag: str | None, *, image_type: bool) -> tuple[bytes, str, str | None] | None:
    """An icon only when its BYTES are a raster (PNG/ICO/GIF/JPEG/WebP magic) — never SVG, never over 512 KB, never
    below `MIN_PIXELS`. The content-type may never claim a document (an SPA answering `/favicon.ico` with its HTML);
    with `image_type` it must also say `image/*` (an icon declared on another host). The extension comes from the
    bytes, not the header."""
    if not body or len(body) > MAX_BYTES or looks_like_svg(body):
        return None
    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if ctype.startswith(_DOCUMENT_TYPES) or (image_type and not ctype.startswith("image/")):
        return None
    ext = _sniff_ext(body)
    if ext is None:
        return None
    smallest = min_dimension(body)
    if smallest is not None and smallest < MIN_PIXELS:
        return None
    return body, ext, etag


def _sniffed(result: FetchResult) -> tuple[bytes, str, str | None] | None:
    """A response from the site itself: a favicon served as `application/octet-stream` or `text/plain` is still an
    icon when its bytes say so; one that says HTML is not."""
    if result.status != 200:
        return None
    return _raster(result.body, result.content_type, result.etag, image_type=False)


@dataclass
class _IconLink:
    url: str
    rel: frozenset
    size: int | None
    dark: bool
    light: bool
    order: int

    def rank(self) -> tuple:
        # The light-scheme (or scheme-less) icon before a dark one; then the largest raster of at least 32 px; then
        # one of unknown size; then a small one; ties in the page's own order.
        size = self.size
        bucket = 0 if size is not None and size >= 32 else (1 if size is None else 2)
        return (self.dark and not self.light, bucket, -(size or 0), self.order)


#: Only `<link …>` and `<base …>` tags are ever looked at, found by one linear scan: a tag runs to the next `>` and may
#: not contain `<`, so a hostile page ("<a" × 256k, unclosed quotes, "<?" × n) costs one pass. The standard library's
#: `HTMLParser` is deliberately NOT used on the page — it is quadratic on such markup (security review of #371: 512 KB
#: of it held the event loop for minutes).
_TAG_RE = re.compile(rb"<(link|base)\b([^<>]*)>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")
MAX_LINK_TAGS = 64


def _tag_attrs(raw: bytes) -> dict[str, str]:
    """A tag's attributes, first occurrence wins, names lowercased, values HTML-unescaped — one linear regex pass."""
    import html as _html

    attrs: dict[str, str] = {}
    for match in _ATTR_RE.finditer(raw.decode("utf-8", "replace")):
        name = match.group(1).lower()
        if name in attrs:
            continue
        value = next((g for g in match.group(2, 3, 4) if g is not None), "")
        attrs[name] = _html.unescape(value)
    return attrs


def _icon_tags(html: bytes) -> tuple[str | None, list[dict[str, str]]]:
    """The first `<base href>` and the first `MAX_LINK_TAGS` `<link>` tags' attributes, in page order."""
    base: str | None = None
    links: list[dict[str, str]] = []
    for match in _TAG_RE.finditer(html[:MAX_BYTES]):
        if match.group(1).lower() == b"base":
            if base is None:
                href = _tag_attrs(match.group(2)).get("href", "").strip()
                base = href or None
            continue
        links.append(_tag_attrs(match.group(2)))
        if len(links) >= MAX_LINK_TAGS:
            break
    return base, links


def _declared_size(sizes: str) -> int | None:
    best = None
    for token in (sizes or "").lower().split()[:16]:
        match = re.fullmatch(r"(\d{1,4})x(\d{1,4})", token)
        if match:
            side = min(int(match.group(1)), int(match.group(2)))
            best = side if best is None else max(best, side)
    return best


def declared_icons(html: bytes, page_url: str) -> list[_IconLink]:
    """The raster icons a homepage declares, best first. Skips `mask-icon` and anything typed or named SVG (those are
    `declared_svg_icons`, asked only when no raster answers), a `data:` icon that is not base64 raster, and any href
    that resolves to something but https."""
    return _declared(html, page_url)[0]


def declared_svg_icons(html: bytes, page_url: str) -> list[str]:
    """The SVG icons a homepage declares (typed `image/svg+xml`, a path ending `.svg`, or a `data:image/svg+xml` URI), in
    page order, at most `MAX_DECLARED_SVGS` — never a `mask-icon` (a one-colour Safari mask, not the site's icon)."""
    return _declared(html, page_url)[1]


def _declared(html: bytes, page_url: str) -> tuple[list[_IconLink], list[str]]:
    base_href, links = _icon_tags(html)
    try:
        base = urljoin(page_url, base_href) if base_href else page_url
    except ValueError:
        base = page_url
    found: dict[str, _IconLink] = {}
    svgs: list[str] = []
    for order, attrs in enumerate(links):
        rel = frozenset(attrs.get("rel", "").lower().split())
        href = attrs.get("href", "").strip()
        if not href or not rel & _ICON_RELS or "mask-icon" in rel:
            continue
        kind = attrs.get("type", "").strip().lower()
        if href.lower().startswith("data:"):
            if _data_svg_icon(href) is not None:
                if href not in svgs:
                    svgs.append(href)
                continue
            if "svg" in kind or _data_icon_type(href) is None:
                continue
            url = href
        else:
            try:
                url = urljoin(base, href)
            except ValueError:
                continue
            if not _plain_https(url):
                continue
            if "svg" in kind or urlparse(url).path.lower().endswith(".svg"):
                if url not in svgs:
                    svgs.append(url)
                continue
        media = attrs.get("media", "").lower().replace(" ", "")
        size = _declared_size(attrs.get("sizes", ""))
        if size is None and rel & {"apple-touch-icon", "apple-touch-icon-precomposed"}:
            size = 180  # Apple's documented size when none is declared
        link = _IconLink(url=url, rel=rel, size=size, dark="prefers-color-scheme:dark" in media,
                         light="prefers-color-scheme:light" in media, order=order)
        if url not in found or link.rank() < found[url].rank():
            found[url] = link
    return sorted(found.values(), key=_IconLink.rank), svgs[:MAX_DECLARED_SVGS]


def _data_svg_icon(uri: str) -> bytes | None:
    """The bytes of a `data:image/svg+xml` icon (base64 or percent-encoded), capped at `svg_raster.MAX_SVG_BYTES` from
    the encoded length BEFORE decoding; None for anything else."""
    import base64
    import binascii
    from urllib.parse import unquote_to_bytes

    head, sep, payload = uri.partition(",")
    if not sep:
        return None
    parts = [p.strip().lower() for p in head[5:].split(";")]
    if parts[0] != "image/svg+xml":
        return None
    cap = svg_raster.MAX_SVG_BYTES
    if "base64" in parts[1:]:
        payload = "".join(payload.split())
        if len(payload) > (cap * 4) // 3 + 4:
            return None
        try:
            body = base64.b64decode(payload, validate=False)
        except (binascii.Error, ValueError):
            return None
    else:
        if len(payload) > cap * 3:
            return None
        body = unquote_to_bytes(payload)
    return body if 0 < len(body) <= cap else None


def _data_icon_type(uri: str) -> str | None:
    """The media type of a base64 raster `data:` URI, else None (SVG, percent-encoded, unknown)."""
    head, sep, _ = uri.partition(",")
    if not sep:
        return None
    parts = [p.strip().lower() for p in head[5:].split(";")]
    if "base64" not in parts[1:] or parts[0] not in _RASTER_DATA_TYPES:
        return None
    return parts[0]


def _decode_data_icon(uri: str) -> tuple[bytes, str, str | None] | None:
    """A `data:` icon's bytes, the decoded size capped at 512 KB BEFORE decoding (from the encoded length), then the same
    raster rules as a download — the declared type must agree that it is an image and the bytes must sniff as one."""
    import base64
    import binascii

    kind = _data_icon_type(uri)
    if kind is None:
        return None
    payload = "".join(uri.partition(",")[2].split())
    if len(payload) > (MAX_BYTES * 4) // 3 + 4:
        return None
    try:
        body = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError):
        return None
    return _raster(body, kind, None, image_type=True)


async def _follow(url: str, allowed: Callable[[str], bool], *, fetcher: Fetcher,
                  resolver: Resolver | None) -> tuple[FetchResult, str] | None:
    """One GET whose every hop (≤ `MAX_REDIRECTS`) passes `allowed`, is no login-walled host and passes the SSRF check
    — a hop anywhere else is a miss, never followed. Returns the response and the URL that answered it."""
    from api.services import reading_hosts

    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if not allowed(current) or reading_hosts.is_walled(current):
            return None
        # The route runs per visible row, so DNS never blocks the event loop: net_guard's async check (off-loop), or
        # an injected resolver (tests).
        safe = (net_guard.is_fetchable_url(current, resolver=resolver) if resolver is not None
                else await net_guard.is_fetchable_url_async(current))
        if not safe:
            return None
        try:
            result = await fetcher(current)
        except Exception as exc:  # a dead host is a monogram, never an error
            logger.debug(f"own-site icon fetch failed: {type(exc).__name__}")
            return None
        if result.status in _REDIRECT_STATUSES and result.location:
            current = urljoin(current, result.location)
            continue
        return result, current
    return None


def _plain_https(url: str) -> bool:
    """https on its default port, with no userinfo: every hop of an own-site icon fetch, same-site redirects included,
    and every icon URL a page declares (security review of #371) — an explicit port or a `user@` is never asked."""
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme == "https" and bool(parsed.hostname) and port is None and "@" not in parsed.netloc)


def _off_site_wall(url: str) -> bool:
    """A hop that would land on a login or consent wall — a consent host, a known sign-in host, or a sign-in path
    (`/login`, `/signin`, `/auth`, `/oauth2`, `/sso`…), the redirect-to-wall rule every other fetch uses
    (`link_enrichment._redirected_to_wall`). Asked of every hop that leaves the saved site, before it is fetched: the
    ToS rail retires a wall without a byte, and an identity provider's icon must never be cached as a site's."""
    from api.services import link_enrichment   # lazy: link_enrichment imports this module's neighbours

    return link_enrichment._redirected_to_wall("", url)


class _Blocked(Exception):
    """The site said no (401/403/407/451): the whole discovery stops, nothing else is asked."""


async def _discover(start: str, *, fetcher: Fetcher, resolver: Resolver | None) -> tuple[bytes, str, str | None] | None:
    """`start` is the host the discovery begins at — the saved link's own host (a subdomain asks its own homepage and
    its own fixed paths); `site` is its registrable domain, the bound every same-site hop is checked against."""
    from api.services import reading_hosts

    site = reading_hosts.site_of(start)
    tried: set[str] = set()
    asked: list[str] = []
    svgs: list[str] = []
    # The sites this discovery may ask: the saved link's own, plus — once its homepage answered from there — the
    # domain the homepage moved to (marks-2, 2026-10-20: a renamed site 301s its homepage to its new domain; refusing
    # that hop left every such site a monogram although a browser tab shows its icon).
    sites = {site}

    def ours(url: str) -> bool:
        return _plain_https(url) and reading_hosts.site_of(url) in sites

    def homepage_hop(url: str) -> bool:
        # A homepage may follow its own redirect to another public, non-walled registrable domain (where the site
        # moved) — every hop still https on the default port, SSRF-checked and never a login host (`_follow`), and
        # never a login or consent wall (`_off_site_wall`, refused before a byte is fetched — security review of #387).
        if not _plain_https(url):
            return False
        if reading_hosts.site_of(url) == site:
            return True
        return own_site_domain(url) is not None and not _off_site_wall(url)

    async def counted(url: str) -> FetchResult:
        asked.append(url)
        return await fetcher(url)

    host = start
    page = await _follow(f"https://{start}/", homepage_hop, fetcher=counted, resolver=resolver)
    if page is None and not asked and start == site and not site.startswith("www."):
        # Nothing was asked: the bare registrable domain has no public address of its own (some sites answer only on
        # their www. host). Ask www. once — the same site, its own SSRF check.
        page = await _follow(f"https://www.{site}/", homepage_hop, fetcher=counted, resolver=resolver)
        if asked:  # the www. host answered (even with a redirect off the site): the fixed paths are asked there
            host = f"www.{site}"
    if page is not None:
        result, final_url = page
        host = urlparse(final_url).hostname or host  # every hop passed `homepage_hop`
        if (moved := reading_hosts.site_of(final_url)) and moved != site:
            sites.add(moved)
        if result.status in _BLOCK_STATUSES:
            raise _Blocked
        ctype = (result.content_type or "").lower()
        if result.status == 200 and result.body and ("html" in ctype or not ctype):
            # Off the event loop: the scan is linear, but 512 KB of it should never hold every other request.
            declared, svgs = await asyncio.to_thread(_declared, result.body, final_url)
            for link in declared[:MAX_DECLARED_ICONS]:
                if link.url.startswith("data:"):
                    got = _decode_data_icon(link.url)
                    if got:
                        return got
                    continue
                tried.add(link.url)
                declared_site = reading_hosts.site_of(link.url)
                own = declared_site in sites
                allowed = (lambda u, d=declared_site: _plain_https(u) and (reading_hosts.site_of(u) == d or ours(u))
                           and (reading_hosts.site_of(u) == site or not _off_site_wall(u)))
                got = await _follow(link.url, allowed, fetcher=fetcher, resolver=resolver)
                if got is None:
                    continue
                answer = got[0]
                if answer.status in _BLOCK_STATUSES and own:
                    raise _Blocked
                if answer.status == 200:
                    icon = _raster(answer.body, answer.content_type, answer.etag, image_type=not own)
                    if icon:
                        return icon
    for path in OWN_SITE_PATHS:
        url = f"https://{host}{path}"
        if url in tried:
            continue
        got = await _follow(url, ours, fetcher=fetcher, resolver=resolver)
        if got is None:
            continue
        result = got[0]
        if result.status in _BLOCK_STATUSES:
            raise _Blocked
        accepted = _sniffed(result)
        if accepted:
            return accepted
    # Only when no raster answered: the SVG icons the page declares (owner 2026-10-20). Fetched under the same rules as
    # a declared raster, then sanitised here (pure Python, off the loop); the first that survives is handed back as
    # ("svg", sanitised text) for `fetch_own_site_icon` to draw outside this budget. SVG bytes are never stored.
    for href in svgs:
        if href.startswith("data:"):
            body = _data_svg_icon(href)
        else:
            body = await _fetch_svg(href, site, sites, fetcher=fetcher, resolver=resolver)
        clean = await asyncio.to_thread(svg_raster.sanitize, body) if body else None
        if clean:
            return clean.encode("utf-8"), "svg", None
    return None


_SVG_TYPES = ("image/svg+xml", "image/svg", "application/svg+xml")


async def _fetch_svg(url: str, site: str, sites: set[str], *, fetcher: Fetcher,
                     resolver: Resolver | None) -> bytes | None:
    """A declared SVG icon's bytes: https, the SSRF guard on every hop, redirects kept on its host's or the site's
    registrable domain, a 200 whose content-type says SVG (on the site itself an XML or octet-stream type also counts),
    at most `svg_raster.MAX_SVG_BYTES`, and bytes that open as SVG. A block from the site stops the discovery."""
    from api.services import reading_hosts

    declared_site = reading_hosts.site_of(url)
    own = declared_site in sites
    allowed = (lambda u: _plain_https(u)
               and (reading_hosts.site_of(u) == declared_site or reading_hosts.site_of(u) in sites)
               and (reading_hosts.site_of(u) == site or not _off_site_wall(u)))
    got = await _follow(url, allowed, fetcher=fetcher, resolver=resolver)
    if got is None:
        return None
    answer = got[0]
    if answer.status in _BLOCK_STATUSES and own:
        raise _Blocked
    ctype = (answer.content_type or "").split(";", 1)[0].strip().lower()
    typed = ctype.startswith(_SVG_TYPES) or (own and ctype in ("", "text/xml", "application/xml",
                                                                "application/octet-stream", "text/plain"))
    body = answer.body or b""
    if answer.status != 200 or not typed or not body or len(body) > svg_raster.MAX_SVG_BYTES or not looks_like_svg(body):
        return None
    return body


async def fetch_own_site_icon(
    site: str, *, fetcher: Fetcher | None = None, resolver: Resolver | None = None
) -> tuple[bytes, str, str | None] | None:
    """The site's own icon, found the way a browser finds it (see the section note): the homepage's declared icons,
    best first, then `OWN_SITE_PATHS`; the first acceptable raster wins; a block (401/403/407/451) from the site stops
    at once; the whole discovery fits `OWN_SITE_BUDGET_SECONDS`. Never the icon service."""
    if fetcher is None:
        if not fetch_allowed():
            return None
        fetcher = _http_get
    from api.services import reading_hosts

    # A subdomain is asked for its own icon first; only when it has none, its registrable domain's (the brand's icon
    # most subdomains share). Each discovery has its own budget; a block from the site stops both.
    apex = reading_hosts.site_of(site)
    found = None
    for start in dict.fromkeys((site, apex)):
        try:
            found = await asyncio.wait_for(_discover(start, fetcher=fetcher, resolver=resolver),
                                           OWN_SITE_BUDGET_SECONDS)
        except _Blocked:
            return None
        except asyncio.TimeoutError:
            logger.debug("own-site icon discovery ran out of its time budget")
            return None
        if found is not None:
            break
    if found is None or found[1] != "svg":
        return found
    # A sanitised SVG: drawn to a PNG out of process (`svg_raster`); only the PNG is ever cached or served.
    drawn = await svg_raster.rasterise(found[0].decode("utf-8"))
    return (drawn, "png", None) if drawn else None


def own_site_hits(memory_path: Path) -> set[str]:
    """Every site with a fresh cached own-site icon for this bank — read-only, no network, nothing created. A source
    row's faces put these first (marks-2: a face shows the site's icon whenever one is already known)."""
    bank = own_site_bank(bank_name(Path(memory_path)))
    directory = meta_path(bank).parent
    return {site for site, entry in read_meta(bank).items()
            if isinstance(entry, dict) and not entry.get("miss") and is_fresh(entry) and entry.get("ext")
            and (directory / f"{site}.{entry['ext']}").exists()}


def _own_entry_current(entry: dict) -> bool:
    """A fresh entry, unless it is a miss an older discovery recorded — that one is asked once more."""
    if not entry or not is_fresh(entry):
        return False
    return not (entry.get("miss") and int(entry.get("v") or 1) < OWN_SITE_DISCOVERY)


async def ensure_own_site_icon(memory_path: Path, site: str, *, fetcher: Fetcher | None = None) -> Path | None:
    """Cache-check -> at most one `fetch_own_site_icon` -> store, under `logos/<bank>/sites/own/`. A hit lasts 30 days,
    a miss 7 (a miss from before `OWN_SITE_DISCOVERY` is retried once); with the gate off (and no injected fetcher)
    nothing is asked and nothing is recorded."""
    bank = own_site_bank(bank_name(Path(memory_path)))
    async with _lock(f"own:{bank}/{site}"):
        entry = read_meta(bank).get(site)
        if _own_entry_current(entry):
            return cached_path(bank, site)
        if fetcher is None and not fetch_allowed():
            return None
        result = await fetch_own_site_icon(site, fetcher=fetcher)
        now = datetime.now(timezone.utc).isoformat()
        if result is None:
            await _record_meta(bank, site, {"fetched_at": now, "miss": True, "etag": None, "ext": None,
                                            "v": OWN_SITE_DISCOVERY})
            return None
        body, ext, etag = result
        path = logos_dir(bank) / f"{site}.{ext}"
        try:
            path.write_bytes(body)
        except OSError as exc:
            logger.warning(f"Could not cache a site icon: {type(exc).__name__}: {exc}")
            return None
        await _record_meta(bank, site, {"fetched_at": now, "miss": False, "etag": etag, "ext": ext,
                                        "v": OWN_SITE_DISCOVERY})
        return path
