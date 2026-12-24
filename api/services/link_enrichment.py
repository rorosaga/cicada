"""M5f Stage 5.57 — Sleep link-enrichment subagent (the John→websites design).

Per ``docs/goals/m5-prep/link-enrichment.md``: when a saved ``media`` link lands
in Sleep with no meaningful description, this bounded subagent records a
``describes`` claim (so the link is retrievable by topic) and, when a person who
shares the media's source episode recommended it, a ``recommends`` claim on that
person, plus bidirectional ``![[…]]`` transclusion in both pages.

Two enrichment paths:

* **§2a reuse (zero LLM, default):** if the media page already carries a
  substantive ``## Description`` (≥ ``link_enrich_min_desc_len`` chars and a
  sentence-ending character), promote that string into a ``describes`` claim — no
  network, no model call. This is the common case (Open-Graph description present
  at ingest but never surfaced as a claim).

* **§2b scour + summarize (bounded LLM):** when the description is absent/thin, a
  single mini-model call summarizes the page. The summarizer is injected via
  ``summarize_fn`` (so tests are hermetic); the default reads the page through
  :func:`default_fetch` (the rail's transport, G61 phase 2 S0) and calls ``settings.litellm_model``. Capped at
  ``link_enrich_max_per_cycle`` calls/cycle; every failure mode is offline-safe.

Idempotency: ``enrichment_attempted`` in the media page frontmatter short-circuits
a second pass. The whole stage is wrapped in a try/except by ``sleep_cycle`` so a
network timeout can never hard-block the cycle; ``link_enrich_enabled=False`` is a
clean kill switch.

Scope note (M5f): the bounded zero-LLM reuse path + recommends/transclusion is
shipped and tested hermetically. The live §2b network fetch is :func:`default_fetch`, handed over only when
``CICADA_ALLOW_CONNECTOR_FETCH`` allows it, behind the injectable ``summarize_fn`` seam; it is
offline-safe (any fetch/LLM failure marks the page attempted and writes no claim).

Reason-aware (vision item 1, 2026-10-28): when the person said why they saved a link (``saved_why.reason_of`` — G191's
answer or a ``## Saved because`` section), the summary is asked to lead with what the page says about that reason
(:data:`_SAVED_WHY`, read by :func:`_summarize_excerpt`). A page described before its reason was given is read again
ONCE for it (:func:`needs_reason_read`, the backfill's third tier): the new ``describes`` claim supersedes the old one
(history kept), Cicada's own summary is replaced, a description the page itself gave never is, and the page is
stamped ``read_for`` with the reason it was read for, whatever the outcome — so a reason costs one read, never a
nightly one. A page the person's own agent read is left alone (its read carried the reason, ``reading_queue``).

G102 cheap slice (2026-09-02): the in-cycle pass above only ever sees the 20
most recent pages of a cycle that had episodes. ``backfill`` (bottom of this
module) is the whole-bank driver (newest saves first since ruling 80, :data:`READ_SAVED_PAGES`) that closes that gap on the
engine-independent Sleep tail and on demand; its rulings (R1-R9) are in
``docs/plans/2026-09-02-link-summaries-backfill.md``.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urlparse

from loguru import logger

# Neither module imports back into ``api.services``: ``engine_errors`` is
# import-free by design and ``git_service`` imports only ``api.models.schemas``,
# so pulling them in at module level creates no cycle.
from api.services import engine_errors, engine_select, git_service, markdown_parser
from api.services.claims import Claim, MalformedClaimsBlockError, parse_claims, write_claims
from api.services.episode_ids import utc_now_iso

# summarize_fn(title, url, settings) -> description string | None
SummarizeFn = Callable[[str, str, object], Awaitable[str | None]]

_SENTENCE_END = (".", "!", "?")


def _is_substantive(text: str, min_len: int) -> bool:
    text = (text or "").strip()
    return len(text) >= min_len and any(ch in text for ch in _SENTENCE_END)


def _extract_description_section(body: str) -> str:
    """Return the ``## Description`` section text of a media page body (or '').

    The ```claims fence is stripped first (the ``entity_body.py`` pattern):
    ``parse_sections`` ends a section at the next H2 or EOF and knows nothing
    about the fence, so on a page whose ``## Description`` is the last H2 —
    every G71 ``/save <url> <reason>`` page, and any media page that received
    an MCP claim — the raw section swallowed the whole serialized claims YAML.
    Two corruptions followed (Task 1 review H1): a ``describes`` claim whose
    text embedded another claim's YAML, and a thin description padded past
    ``link_enrich_min_desc_len`` by that YAML so the page took the zero-LLM
    reuse tier instead of the fetch tier and was marked done with garbage.
    """
    from api.services.claims import strip_claims_block
    from api.services.entity_body import parse_sections

    return (parse_sections(strip_claims_block(body)).get("Description", "") or "").strip()


# A ``describes`` claim is a gist, not a copy of the page (G140 final review).
DESCRIBES_CLAIM_LIMIT = 400


def _claim_description(text: str, min_len: int = 0) -> str:
    """The part of a ``## Description`` that may become a ``describes`` claim.

    Why a clip: G140 Q-R12 keeps a Vimeo/Loom description (up to
    ``media_ingestor.DESCRIPTION_LIMIT`` = 5,000 chars — chapter stamps,
    credits, sign-up links). Before that the field was ``""``, so a video page
    took the fetch+summarize tier and got a short summary. Kept whole, the
    zero-LLM reuse tier copied all 4,433 chars of a probe description word
    for word into the claim's text AND object, and ``get_perspective`` /
    recall printed it unclipped. The full description stays on the page and
    in the episode — "spans, not copies" (G118); the claim carries its gist.

    The rule, deterministic and engine-free: drop every line that opens with a
    timestamp (``video_chapters.opens_with_stamp`` — the parser's own reading,
    so the two can never disagree about which lines are chapters), take the
    first paragraph, and only when that paragraph is shorter than ``min_len``
    keep adding the next ones (a one-line hook above the real blurb must not
    push an otherwise substantive page to the paid fetch tier). Newlines fold
    to spaces; the result is cut at ``DESCRIBES_CLAIM_LIMIT`` on a word
    boundary. The substantive check runs on THIS text, so the tier a page
    takes matches what would actually be written.
    """
    from api.services import video_chapters

    paragraphs: list[str] = []
    current: list[str] = []
    for line in (text or "").splitlines():
        if not line.strip():
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if video_chapters.opens_with_stamp(line):
            continue
        current.append(line.strip())
    if current:
        paragraphs.append(" ".join(current))

    out = ""
    for para in paragraphs:
        out = f"{out} {para}".strip() if out else para
        if len(out) >= max(min_len, 1):
            break
    return _cap_claim_text(out)


def _cap_claim_text(text: str) -> str:
    """Fold whitespace and cut at ``DESCRIBES_CLAIM_LIMIT`` on a word boundary.

    The ellipsis counts toward the limit, so a capped text capped again is
    unchanged — ``_build_describes_claim`` applies this as the last guard for
    every tier (a fetched summary is short by prompt, not by construction),
    and the reuse tier's text has already been through it.
    """
    out = " ".join((text or "").split())
    if len(out) <= DESCRIBES_CLAIM_LIMIT:
        return out
    cut = out[: DESCRIBES_CLAIM_LIMIT - 1]
    space = cut.rfind(" ")
    if space > DESCRIBES_CLAIM_LIMIT // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:-\u2013\u2014") + "…"


def _claim_id(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("\x00".join(parts).encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


def _build_describes_claim(media_id: str, text: str, episode: str, today: str, model: str) -> Claim:
    text = _cap_claim_text(text)
    return Claim(
        id=_claim_id("clm_describes", media_id, text[:64]),
        text=text,
        subject=media_id,
        predicate="describes",
        object=text,
        object_kind="literal",
        observer="agent",
        context="general",
        epistemic="explicit",
        source_trust="agent_extracted",
        confidence=0.75,
        valid_from=today,
        recorded_at=today,
        source_episodes=[episode] if episode else [],
        authored_by=model or "unknown",
        origin="sleep/link_enrichment",
    )


def _said_on(memory_path: Path, episode_id) -> str:
    """The day the conversation that shared a link was said, in the person's zone (ruling 34): the episode's
    ``timestamp``, else its id's day; ``""`` when neither dates it. Before 2026-10-22 this was ``str(ep)[:10]`` of the
    episode id — ``ep_2026-10`` — so a ``recommends`` claim's ``valid_from`` was never a day."""
    from api.services import ask_sources

    return ask_sources.said_day(memory_path, str(episode_id or ""))


def _build_recommends_claim(
    person_id: str, media_id: str, title: str, url: str, episode_date: str, today: str, model: str
) -> Claim:
    text = f"{person_id.replace('-', ' ').title()} recommended {title} ({url})."
    return Claim(
        id=_claim_id("clm_recommends", person_id, media_id),
        text=text,
        subject=person_id,
        predicate="recommends",
        object=media_id,
        object_kind="node",
        observer="agent",
        context="general",
        epistemic="explicit",
        source_trust="agent_extracted",
        confidence=0.80,
        valid_from=episode_date or today,
        recorded_at=today,
        source_episodes=[],
        authored_by=model or "unknown",
        origin="sleep/link_enrichment",
    )


def _append_claim(filepath: Path, new_claim: Claim) -> bool:
    """Append ``new_claim`` to a page's ```claims block (dedupe by id). True if added."""
    parsed = markdown_parser.parse(filepath)
    try:
        claims = parse_claims(parsed.body, strict=True)
    except MalformedClaimsBlockError as exc:
        logger.error(f"corrupt ```claims block on {filepath.name}, skipping enrichment: {exc}")
        return False
    if any(c.id == new_claim.id for c in claims):
        return False
    claims.append(new_claim)
    markdown_parser.write(filepath, parsed.frontmatter, write_claims(parsed.body, claims))
    return True


def _add_transclusion(filepath: Path, subsection: str, target_id: str) -> None:
    """Idempotently add a ``![[target_id]]`` embed under a ``## Related`` subsection.

    Read-only embed (transclusion_resolver depth-cap/cycle-guard applies at render
    time); we only author the directive. No-op if the embed already exists.
    """
    parsed = markdown_parser.parse(filepath)
    body = parsed.body or ""
    embed = f"![[{target_id}]]"
    if embed in body:
        return
    block = f"### {subsection}\n{embed}"
    if "## Related" in body:
        # Append the embed under the existing Related section.
        body = body.rstrip() + f"\n\n{block}\n"
    else:
        body = body.rstrip() + f"\n\n## Related\n\n{block}\n"
    markdown_parser.write(filepath, parsed.frontmatter, body)


def _set_attempted(filepath: Path, status: str | None = None) -> None:
    parsed = markdown_parser.parse(filepath)
    parsed.frontmatter["enrichment_attempted"] = True
    if status:
        parsed.frontmatter["enrichment_status"] = status
    markdown_parser.write(filepath, parsed.frontmatter, parsed.body)


def _excluded_media(url: str, mtype: str) -> bool:
    """Media this module never fetches: YouTube/video (oEmbed only, no page
    text), Instagram (login-walled), LinkedIn (ToS §8.2 — G71 §3 fix round:
    excluding it here closes the backdoor that ingest-time's ``enrich()``
    short-circuit would otherwise leave open — a LinkedIn page has no
    description at save time by design, so it would be the *first* thing a
    Sleep-time live fetch picks up and scrapes). Shared by the in-cycle
    ``_candidates`` and the backfill scan so the two can never disagree
    about what is off-limits.

    Paper links and arxiv.org pages too (``papers.never_scraped``, L final
    review finding 4): a bookmarked arXiv link that no folder made a paper page
    was still a backfill candidate."""
    from api.services import reading_hosts
    from api.services.papers import never_scraped

    if never_scraped(url):
        return True
    # R-RW4 (G166): the one closed set of login-walled hosts (X, Facebook, TikTok
    # and Reddit join LinkedIn and Instagram, matched on a dot boundary). It is
    # shared with `fact_sources.is_refused_host` and `link_recon`, so a source
    # on such a host reads as needing the person's login there too.
    if reading_hosts.is_walled(url):
        return True
    url = (url or "").lower()
    mtype = (mtype or "").lower()
    if mtype in ("youtube", "video") or "youtube.com" in url or "youtu.be" in url:
        return True
    return "instagram.com" in url or "linkedin.com" in url


#: Ruling 80 (owner 2026-11-24: "if i save it already has a reason"; the coordinator's reading, pending the owner's
#: confirmation): when Sleep reads a save, the public page behind its link is read too — by the existing path (the
#: connector fetch gate, the per-cycle caps, never a walled site, a video or a paper) — and the saves read first are
#: the newest (the backfill's order; the in-cycle pass was always most recent first). ``False`` turns it off: a page
#: whose every save has no words of the person's, and that nobody talked about, is then never fetched or described
#: (the plan's first reading), and the backfill is oldest-imported first again.
READ_SAVED_PAGES = True


def lean_page(memory_path: Path, fm: dict) -> bool:
    """A saved page whose save no model reads: every episode it rests on is stored as a bare save or a list save (ruling
    62, ``history_index.kind``). No model describes it, no recon relates it and no claim is written until one of them
    gets its read, whatever the page's description: a save Sleep reads (or owes a read) is not lean, so its public page
    is read like any other (ruling 80, :data:`READ_SAVED_PAGES`). With the switch off, a page every episode of which is
    a save with no words of the person's and no mention (``read_asked``) stays lean whatever its read state. A page with
    no episode on record is not one (it did not come through a saving door)."""
    from api.services import bank_index, history_index, saved_reading

    episodes = [str(e).split("#", 1)[0] for e in (fm.get("source_episodes") or []) if str(e).startswith("ep_")]
    found = [bank_index.file(Path(memory_path), "episodes", f"{e}.md") for e in episodes]
    held = [f for f in found if f is not None]
    if not held:
        return False
    if all(history_index.kind(f.frontmatter) in ("saved", "list") for f in held):
        return True
    return not READ_SAVED_PAGES and all(
        saved_reading.no_words_of_his(f.frontmatter) and not f.frontmatter.get(history_index.WOKEN_KEY) for f in held)


def _newest_first(fm: dict) -> str:
    """The sort key of the in-cycle pass: when the page was last mentioned, else (a page only saves made has no mention)
    the day its save was made."""
    return str(fm.get("last_referenced") or "") or _saved_sort_key(fm)


def _candidates(memory_path: Path, max_per_cycle: int, *, min_len: int = 120,
                scour_floor: int = 0, retry_days: int = 30) -> list[Path]:
    """Media pages needing IN-CYCLE enrichment: type==media, not an excluded
    host (``_excluded_media``), not junk (``classify_page`` — G86: a cookie
    banner must never be summarized), not already attempted, and — for a page
    that would need a fetch — not on a site :class:`SiteRecord` holds, nor inside
    the ``retry_days`` backoff a failed fetch stamped, a refused one for good (the tail backfill stamps ``fetch_status`` only, so
    the ``enrichment_attempted`` gate alone never sees it). Capped at
    ``max_per_cycle`` (most recent first). The whole-bank pass (:data:`READ_SAVED_PAGES`)
    over pages this one never reaches is ``backfill`` below.

    The cap is one budget over two kinds of page: *reuse* (a substantive
    description already on the page, no LLM) and *scour* (needs a summary). Most
    recent first across both would let 20 reuse pages starve every scour page,
    so ``scour_floor`` slots are reserved for scour pages that exist (Track C,
    the same rule as ``backfill``'s ``fetch_floor``); unused ones go back to
    reuse. ``0`` (the default) keeps the plain most-recent-first cut."""
    entities_dir = memory_path / "entities"
    if not entities_dir.exists():
        return []
    out: list[tuple[str, Path, bool]] = []
    sites = SiteRecord(date.today(), retry_days)
    links: dict[Path, str] = {}
    for fp in entities_dir.glob("media-*.md"):
        try:
            parsed = markdown_parser.parse(fp)
        except Exception:
            continue
        fm = parsed.frontmatter or {}
        if fm.get("type") == "media":
            sites.page(fm)
        if fm.get("type") != "media" or fm.get("enrichment_attempted"):
            continue
        if lean_page(memory_path, fm):
            continue
        # R-LS19: a paper page is described by the arXiv/Crossref APIs
        # (`paper_metadata`), never by a page fetch of arxiv.org.
        from api.services.papers import is_paper

        if is_paper(fm):
            continue
        media = fm.get("media") or {}
        mtype = str(media.get("media_type", ""))
        url = str(media.get("url", ""))
        if _excluded_media(url, mtype):
            continue
        if classify_page(str(fm.get("name") or ""), url) is not None:
            continue
        reuse = _is_substantive(_claim_description(_extract_description_section(parsed.body), min_len), min_len)
        # A reuse page needs no network; a page that would be fetched honours the 30-day backoff.
        if not reuse and (_not_web(url) or _in_fetch_backoff(fm, date.today(), retry_days)):
            continue
        links[fp] = url
        out.append((_newest_first(fm), fp, reuse))
    out = [t for t in out if t[2] or not sites.held(links[t[1]])]
    out.sort(key=lambda t: t[0], reverse=True)
    if scour_floor <= 0:
        return [fp for _, fp, _ in out[:max_per_cycle]]
    scour = [t for t in out if not t[2]]
    reserved = min(len(scour), scour_floor, max_per_cycle)
    reuse_taken = [t for t in out if t[2]][: max_per_cycle - reserved]
    picked = reuse_taken + scour[: max_per_cycle - len(reuse_taken)]
    picked.sort(key=lambda t: t[0], reverse=True)
    return [fp for _, fp, _ in picked]


def _episode_persons(memory_path: Path, changes: list[dict]) -> dict[str, list[str]]:
    """episode_id -> [person entity ids resolved this cycle] (for recommends)."""
    out: dict[str, list[str]] = {}
    entities_dir = memory_path / "entities"
    for change in changes or []:
        if not isinstance(change, dict):
            continue
        pid = change.get("id")
        if not pid:
            continue
        etype = (change.get("entity") or {}).get("type")
        if etype is None:
            fp = entities_dir / f"{pid}.md"
            if fp.exists():
                etype = (markdown_parser.parse(fp).frontmatter or {}).get("type")
        if etype != "person":
            continue
        eps = set(change.get("source_episodes") or [])
        if change.get("source_episode"):
            eps.add(change["source_episode"])
        for ep in eps:
            if ep:
                out.setdefault(ep, []).append(pid)
    return out


#: The last ``FetchResult`` status ``default_summarize`` saw, in the caller's own
#: task context (a coroutine awaited directly shares it). ``enrich_media_links``
#: reads and clears it so a wall the in-cycle pass hit is stamped on the page
#: (G166): the summarizer's contract is a string, and a wall is not one.
_LAST_FETCH_STATUS: "contextvars.ContextVar[str | None]" = contextvars.ContextVar("link_fetch_status", default=None)


#: The person's reason for saving the page being summarized (one line), set by the caller around one summary and read
#: by :func:`_summarize_excerpt` — so every injected summarizer keeps its signature and only the live prompt changes.
_SAVED_WHY: "contextvars.ContextVar[str | None]" = contextvars.ContextVar("link_saved_why", default=None)
#: The frontmatter stamp that says which reason a page was last read for (:func:`reason_key`).
READ_FOR_KEY = "read_for"


def page_reason(memory_path: Path, fm: dict):
    """The newest reason the person gave for saving this media page (``saved_why.Reason``), or None."""
    from api.services import saved_why

    return saved_why.reason_of(memory_path, fm.get("source_episodes") or [])


def reason_key(reason) -> str:
    """A reason's stamp: when it was said, or — a ``## Saved because`` reason, as old as the save — its words' hash."""
    if reason is None:
        return ""
    return reason.at or ("text:" + hashlib.sha1(reason.text.encode("utf-8")).hexdigest()[:10])


def needs_reason_read(fm: dict, reason) -> bool:
    """A page described before the person said why they saved it, never read for that reason, and not read by the
    person's own agent."""
    return (reason is not None and str(fm.get(READ_FOR_KEY) or "") != reason_key(reason)
            and not isinstance(fm.get("read"), dict))


def _reason_prompt(why: str | None) -> str:
    if not why:
        return ""
    return ("The person saved this page and said why: " + " ".join(why.split())[:240] + "\n"
            "Lead with what the page itself shows or says about that (for its design, what the design looks like; for "
            "the product, what it does), then what the page is about. Write about the page only: never mention the "
            "person, their reason or \"the user\". At most 2 sentences. If the page says nothing about it, describe "
            "the page as usual.\n\n")


async def default_summarize(title: str, url: str, settings) -> str | None:
    """The live §2b summarizer for Stage 5.57: the rail's own read of the page,
    then one bounded mini-model call. ``None`` unless the page came back ``ok``.

    G61 phase 2 S0 (spec §2, plan R-AC18): this used to open its own client on
    ``media_ingestor._TIMEOUT`` (5 s) with the default proxy environment, no
    401/403 handling, and ``resp.text[:_MAX_READ]`` — which downloads the WHOLE
    body before slicing it to 1.5 MB, so no byte cap applied at all. It now reads
    through :func:`default_fetch`, the rail's reference transport (4 s, ≤ 512 KB
    streamed, no cookies, ``trust_env=False``, net_guard on every hop, a block or
    a wall redirect is ``blocked`` and never retried), so Sleep has exactly one
    way to read a page. Whether Sleep may call it at all is the caller's gate
    (``sleep_cycle._link_summarizer``), as it is for the G102 backfill.

    Kept out of the hermetic test path: ``enrich_media_links`` only invokes a
    summarizer that is explicitly passed in.
    """
    result = await default_fetch(url, settings)
    _LAST_FETCH_STATUS.set(result.status)
    if result.status != "ok" or not result.text:
        return None
    return await _summarize_excerpt(title, result.text, url, settings)


async def _summarize_excerpt(title: str, excerpt: str, url: str, settings) -> str | None:
    """One bounded mini-model call over an already-fetched excerpt."""
    try:
        from api.services.price_supplement import load_litellm
        litellm = load_litellm()

        from api.services.providers import resolve_llm_fn

        prompt = (
            "You are summarizing a web page for a personal memory system.\n"
            "Given the page title and a text excerpt, write a 1-2 sentence "
            "description of what this site or page is about. Be specific about the "
            'topic. Be concise. Do not start with "This site" or "This page".\n\n'
            + _reason_prompt(_SAVED_WHY.get())
            + f"Title: {title}\nExcerpt:\n{excerpt}\n\nDescription (1-2 sentences):"
        )
        llm_fn = resolve_llm_fn(
            settings,
            model=getattr(settings, "litellm_model", "") or "gpt-5.4-mini",
            completion=litellm.acompletion,
            stage="enrichment",
        )
        response = await llm_fn(
            messages=[{"role": "user", "content": prompt}],
            # A reason asks for the part that answers it first: two full sentences, never one cut mid-word.
            max_tokens=160 if _SAVED_WHY.get() else 100,
            temperature=0,
        )
        text = (response.choices[0].message.content or "").strip()
        return text or None
    except Exception as e:
        if _is_engine_failure(e):
            # R9 (G102 backfill): an engine that cannot work — signed-out
            # Claude, a bad API key, a missing model — is not a page that
            # cannot be described. Propagate so the backfill driver aborts
            # the LLM tier and leaves the page a candidate, instead of
            # stamping a 30-day `failed:no_summary` on every link in the
            # run. In-cycle `enrich_media_links` catches this itself and
            # marks `no_description`, exactly as a None return did (G74(a)
            # is the precedent: `_llm_judge_same_entity` re-raises too).
            raise
        logger.warning(f"link summarize LLM failed for {url}: {type(e).__name__}: {e}")
        return None


def _extract_visible_text(html: str, limit: int) -> str:
    """BeautifulSoup visible-text extractor (headings + main/article/body)."""
    try:
        from bs4 import BeautifulSoup
    except Exception:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    parts: list[str] = []
    for h in soup.find_all(["h1", "h2"]):
        t = h.get_text(strip=True)
        if t:
            parts.append(t)
    main = soup.find("main") or soup.find("article") or soup.body
    if main:
        parts.append(main.get_text(" ", strip=True))
    return " ".join(parts)[:limit].strip()


async def enrich_media_links(
    memory_path: Path,
    changes: list[dict],
    settings,
    *,
    max_per_cycle: int | None = None,
    summarize_fn: SummarizeFn | None = None,
) -> int:
    """Enrich thin/absent media descriptions into ``describes`` (+ ``recommends``)
    claims with bidirectional transclusion. Returns the count of media entities
    enriched. Offline-safe; never raises out (the caller also wraps it)."""
    memory_path = Path(memory_path)
    if not bool(getattr(settings, "link_enrich_enabled", True)):
        return 0

    cap = max_per_cycle if max_per_cycle is not None else int(
        getattr(settings, "link_enrich_max_per_cycle", 20) or 20
    )
    min_len = int(getattr(settings, "link_enrich_min_desc_len", 120) or 120)
    model = getattr(settings, "litellm_model", "") or "unknown"
    today = str(date.today())

    # Track C: with a summarizer wired, scour pages keep a floor of the cycle's
    # cap so a run of reuse-ready pages never starves reading the rest.
    retry_days = int(getattr(settings, "link_enrich_fetch_retry_days", 30) or 30)
    candidates = _candidates(memory_path, cap, min_len=min_len, retry_days=retry_days,
                             scour_floor=fetch_floor(settings, cap) if summarize_fn is not None else 0)
    if not candidates:
        return 0

    episode_persons = _episode_persons(memory_path, changes)
    entities_dir = memory_path / "entities"
    enriched = 0

    for media_fp in candidates:
        parsed = markdown_parser.parse(media_fp)
        fm = parsed.frontmatter or {}
        media = fm.get("media") or {}
        url = str(media.get("url", "") or "")
        media_id = media_fp.stem
        title = str(fm.get("name", media_id) or media_id)
        episodes = fm.get("source_episodes") or []
        episode = str(episodes[0]) if episodes else ""

        # §2a reuse path: a substantive on-page description -> claim, no LLM.
        desc = _claim_description(_extract_description_section(parsed.body), min_len)
        description: str | None = None
        read_now = False   # the page's words were read now (a fetch), not reused from the page
        if _is_substantive(desc, min_len):
            description = desc
        elif summarize_fn is not None:
            # §2b scour path (injected/hermetic in tests; default does the real
            # fetch+LLM). Offline-safe: a None/short return writes no claim.
            _LAST_FETCH_STATUS.set(None)
            reason = page_reason(memory_path, fm)
            token = _SAVED_WHY.set(reason.text if reason else None)
            try:
                summary = await summarize_fn(title, url, settings)
            except Exception as e:
                logger.warning(f"link summarize failed for {media_id}: {type(e).__name__}: {e}")
                summary = None
            finally:
                _SAVED_WHY.reset(token)
            if reason is not None:
                _stamp(media_fp, **{READ_FOR_KEY: reason_key(reason)})
            walled = _LAST_FETCH_STATUS.get()
            _LAST_FETCH_STATUS.set(None)
            if walled in ("blocked", "login_wall", "interstitial"):
                # G166: the in-cycle read hit a wall — say so on the page, in the backfill's
                # own keys, so the site surfaces now and the 30-day backoff holds.
                _stamp(media_fp, fetch_status=walled, fetch_attempted_at=today)
            if summary and len(summary.strip()) >= 20:
                description = summary.strip()
                read_now = True

        if not description:
            # Nothing usable — mark attempted so we don't re-spend next cycle.
            _set_attempted(media_fp, status="no_description")
            continue

        describes = _build_describes_claim(media_id, description, episode, today, model)
        _append_claim(media_fp, describes)
        _set_attempted(media_fp)
        if read_now:
            # Owner rulings 2026-10-14: a link card's "Read Oct 2" is the day Cicada read the site's words.
            _stamp(media_fp, read_at=utc_now_iso())
        enriched += 1

        # recommends + bidirectional transclusion for any person sharing the episode.
        for ep in episodes:
            for person_id in episode_persons.get(str(ep), []):
                person_fp = entities_dir / f"{person_id}.md"
                if not person_fp.exists():
                    continue
                rec = _build_recommends_claim(
                    person_id, media_id, title, url, _said_on(memory_path, ep) or today, today, model
                )
                _append_claim(person_fp, rec)
                _add_transclusion(person_fp, "Recommended links", media_id)
                _add_transclusion(media_fp, "Recommended by", person_id)

    return enriched


# --------------------------------------------------------------------------- #
# Backfill over EXISTING media pages (G102 cheap slice, 2026-09-02)
# --------------------------------------------------------------------------- #
#
# ``enrich_media_links`` above already globs the whole bank — but it only runs
# inside ``sleep_cycle._run_stages`` after Stage 5 (an idle night enriches
# nothing), takes the 20 MOST RECENT pages per cycle (a bulk import's older
# pages are never reached), and never retries an ``enrichment_attempted`` page
# (one failed fetch retires a link for good). Measured on the live bank
# 2026-09-02: 603 media pages, 370 with a ``## Description``, 210 of them
# substantive, ZERO ``describes`` claims. ``backfill`` closes those three gaps:
# it runs on the engine-independent Sleep tail (idle nights included) and on
# demand, newest saves first (:data:`READ_SAVED_PAGES`), keyed on the one fact that matters — "does
# this page carry a ``describes`` claim yet?" — with a dated fetch backoff.
# Every tier here reuses the helpers above verbatim.

FETCH_TIMEOUT_S = 4.0
FETCH_MAX_BYTES = 512_000
FETCH_MAX_REDIRECTS = 5
MIN_SUMMARY_CHARS = 20
DESCRIPTION_PREVIEW_CHARS = 280


@dataclass
class FetchResult:
    """``status``: ``ok`` | ``blocked`` | ``login_wall`` | ``interstitial`` | ``failed:<reason>``.
    ``text`` is the visible-text excerpt when ``ok``. Recorded on the media
    page as ``fetch_status`` so a failure is visible and not retried nightly."""

    status: str
    text: str | None = None


# fetch_fn(url, settings) -> FetchResult
FetchFn = Callable[[str, object], Awaitable[FetchResult]]
# summarize_fn(title, excerpt, url, settings) -> description | None  (== _summarize_excerpt)
ExcerptSummarizeFn = Callable[[str, str, str, object], Awaitable[str | None]]

_INTERSTITIAL_TITLE_RE = re.compile(
    r"^\s*(before you continue|antes de continuar|avant de continuer|"
    r"bevor (sie|du) (fortfahren|fortfährst)|prima di continuare)",
    re.IGNORECASE,
)
_LOGIN_TITLE_RE = re.compile(
    r"^\s*(sign in|log ?in|log on|iniciar sesi[oó]n|anmelden|se connecter)\b",
    re.IGNORECASE,
)
_LOGIN_HOSTS = frozenset({
    "accounts.google.com", "login.microsoftonline.com", "login.live.com",
    "auth.openai.com", "appleid.apple.com", "login.salesforce.com",
})
# A login-page PATH the user saved. Deliberately narrow: ``auth``/``oauth2``/
# ``sso`` were dropped (Task 1 review M1) because developer bookmarks are dense
# with ``/guides/auth``-style documentation paths, and a ``login_wall`` verdict
# is permanent — ``backfill`` stamps ``enrichment_status: junk`` and
# ``scan_backfill`` never revisits it. R2 wants a login WALL detector, not
# "a page about authentication".
_LOGIN_PATH_RE = re.compile(r"/(login|log-in|signin|sign-in|sign_in)(/|$|\?)", re.IGNORECASE)
# The wider set is honoured only for a REDIRECT TARGET in ``default_fetch``:
# being bounced from the saved URL onto ``/oauth2/…`` or ``/sso`` is a
# wall, whereas saving such a URL on purpose is not.
_LOGIN_REDIRECT_PATH_RE = re.compile(
    r"/(login|log-in|signin|sign-in|sign_in|auth|oauth2?|sso)(/|$|\?)", re.IGNORECASE
)


def classify_page(title: str, url: str) -> str | None:
    """``"interstitial"`` / ``"login_wall"`` / ``None`` — zero network.

    G86: 148 live bookmarks are Google consent interstitials ("Before you
    continue…", plus 27 on the Portuguese variant) that collapsed onto one
    entity; recon over them would extract entities from a cookie banner.
    G102's ToS rail: a login wall is never fetched, never worked around. Both
    are decided from the title + URL the page already carries, so junk is
    retired before a single byte is fetched.
    """
    text = (title or "").strip()
    if _INTERSTITIAL_TITLE_RE.match(text):
        return "interstitial"
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if host.startswith("consent."):
        return "interstitial"
    if host in _LOGIN_HOSTS:
        return "login_wall"
    if _LOGIN_TITLE_RE.match(text) or _LOGIN_PATH_RE.search(parsed.path or ""):
        return "login_wall"
    return None


def _redirected_to_wall(requested: str, final: str) -> bool:
    """True when following ``requested`` LANDED on a consent/login page.

    ``final`` gets the full ``classify_page`` treatment, plus the wider
    ``_LOGIN_REDIRECT_PATH_RE`` — but that one only when the server actually
    moved us (``final`` differs from ``requested``): httpx reports the final
    URL even when no redirect happened, so without that check a saved
    ``/guides/auth`` docs page would be ``blocked`` by the very regex M1
    removed from ``classify_page``.
    """
    if classify_page("", final) is not None:
        return True
    if final.rstrip("/") == (requested or "").rstrip("/"):
        return False
    try:
        path = urlparse(final).path or ""
    except ValueError:
        return False
    return bool(_LOGIN_REDIRECT_PATH_RE.search(path))


def _html_title(html: str) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        return (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    except Exception:
        return ""


@dataclass
class PageIdentity:
    """What a site says about itself, for :func:`fetch_identity` — never stored, only judged
    (``site_sources.judge``). ``status`` is a :class:`FetchResult` status; ``cross_site`` says the final host is a
    different site from the one asked for (a redirect to somebody else's domain)."""

    status: str
    final_url: str = ""
    title: str = ""
    site_name: str = ""
    meta_description: str = ""
    excerpt: str = ""
    cross_site: bool = False


def _meta_content(soup, *keys: tuple[str, str]) -> str:
    for attr, value in keys:
        tag = soup.find("meta", attrs={attr: value})
        if tag is not None and str(tag.get("content") or "").strip():
            return " ".join(str(tag["content"]).split())
    return ""


async def fetch_identity(url: str, settings=None) -> PageIdentity:
    """Read ONE page as Cicada's own rail does (:func:`_stream_html`: 4 s, ≤ 512 KB, no cookies, ``net_guard``, a block
    never retried) and return what it says about itself: title, ``og:site_name``, meta description and a short visible-
    text excerpt. A walled host is never asked (``reading_hosts.is_walled``), so the caller need not remember to
    check. Never raises."""
    from api.services import reading_hosts

    if not url or reading_hosts.is_walled(url):
        return PageIdentity("blocked")
    status, html, final = await _stream_html(url)
    if status != "ok":
        return PageIdentity(status)
    if classify_page(_html_title(html), "") == "interstitial":
        return PageIdentity("interstitial")
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        site_name = _meta_content(soup, ("property", "og:site_name"), ("name", "application-name"))
        description = _meta_content(soup, ("name", "description"), ("property", "og:description"))
    except Exception:
        site_name = description = ""
    excerpt = _extract_visible_text(html, int(getattr(settings, "link_enrich_excerpt_chars", 2000) or 2000))
    return PageIdentity(
        "ok", final_url=final, title=_html_title(html), site_name=site_name, meta_description=description,
        excerpt=excerpt,
        cross_site=bool(final) and reading_hosts.site_of(final) != reading_hosts.site_of(url))


def _declared_charset(raw: bytes) -> str:
    """The charset a page names in its own ``<meta>`` when its answer named none, else UTF-8: a page in another script
    read as UTF-8 is a page of replacement marks."""
    import codecs

    found = re.search(rb"<meta[^>]{0,200}charset\s*=\s*[\"']?\s*([A-Za-z0-9_.:-]{2,40})", raw[:4096], re.IGNORECASE)
    try:
        name = codecs.lookup(found.group(1).decode("ascii")).name if found else "utf-8"
        "".encode(name)   # a text codec, not one of Python's byte transforms
    except (LookupError, ValueError):
        return "utf-8"
    return "utf-8" if name.startswith("utf-16") else name   # a page whose tag could be read is not UTF-16


async def _stream_html(url: str) -> tuple[str, str, str]:
    """``(status, html, final_url)`` — the ONE transport of every page Cicada reads on its own rail: fresh client per
    call, no cookies, no proxy env, Cicada's own User-Agent, 4 s, ≤ 5 redirects, the body streamed and cut at 512 KB,
    HTML/text only, every hop through ``net_guard``. 401/403/407/451 — or a redirect that lands on a consent/login
    host, or a refusal or captcha answered with status 200 (``page_text.refused``) — is ``blocked`` and is never retried
    with different headers. ``status`` is ``ok`` or a ``FetchResult`` status
    (``blocked`` | ``failed:<reason>``); ``html`` and ``final_url`` are empty unless ``ok``. Never raises.
    Shared by :func:`default_fetch` and :func:`fetch_identity` (G61 S3-b), so a site check is exactly a link read."""
    if not url:
        return "failed:no_url", "", ""
    from api.services import net_guard, page_text  # G135 R-R10

    if not await net_guard.is_fetchable_url_async(url):
        unresolved = await asyncio.to_thread(net_guard.is_unresolved, url)
        return "failed:no_host" if unresolved else "failed:private_host", "", ""
    try:
        import httpx

        from api.services.media_ingestor import USER_AGENT

        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT_S, follow_redirects=True, max_redirects=FETCH_MAX_REDIRECTS,
            headers={"User-Agent": USER_AGENT}, trust_env=False,
            event_hooks={"request": [net_guard.httpx_request_guard]},
        ) as client:
            async with client.stream("GET", url) as resp:
                if resp.status_code in (401, 403, 407, 451) or "challenge" in (
                        resp.headers.get("cf-mitigated") or "").lower():   # a bot check, whatever its status
                    return "blocked", "", ""
                if resp.status_code >= 400:
                    return f"failed:http_{resp.status_code}", "", ""
                if _redirected_to_wall(url, str(resp.url)):
                    return "blocked", "", ""
                ctype = (resp.headers.get("content-type") or "").lower()
                if "html" not in ctype and "text" not in ctype:
                    return "failed:content_type", "", ""
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= FETCH_MAX_BYTES:
                        break
                raw = b"".join(chunks)[:FETCH_MAX_BYTES]
                html = raw.decode(resp.charset_encoding or _declared_charset(raw), errors="replace")
                if await asyncio.to_thread(page_text.refused, html):
                    return "blocked", "", ""
                return "ok", html, str(resp.url)
    except net_guard.UnsafeURL:
        # A public page redirected inward (the request hook refused the hop).
        return "failed:private_host", "", ""
    except Exception as e:
        logger.warning(f"link fetch failed for {url}: {type(e).__name__}")
        return f"failed:{type(e).__name__}", "", ""


async def default_fetch(url: str, settings) -> FetchResult:
    """The live page fetch for the backfill's §2b tier — robots-lite (R8), over :func:`_stream_html`. A fetched page
    whose title is an interstitial is ``interstitial`` (G86), a sign-in page at its own address ``login_wall``, both
    decided before any text is looked for. The words are ``page_text.read``'s: Cicada's own finder, then a better one
    over the same answer, never a second request. Never raises."""
    from api.services import page_text

    status, html, _final = await _stream_html(url)
    if status != "ok":
        return FetchResult(status)
    if classify_page(_html_title(html), "") == "interstitial":
        return FetchResult("interstitial")
    if await asyncio.to_thread(page_text.sign_in, html):
        return FetchResult("login_wall")
    excerpt = await asyncio.to_thread(
        page_text.read, html, int(getattr(settings, "link_enrich_excerpt_chars", 2000) or 2000))
    if not excerpt:
        return FetchResult("failed:empty_body")  # drawn in the browser, a menu, or nothing — out of scope
    return FetchResult("ok", excerpt)


@dataclass
class _Candidate:
    path: Path
    media_id: str
    title: str
    url: str
    episode: str
    description: str
    sort_key: str
    why: str = ""          # the person's reason for the save (one line), when they gave one
    why_key: str = ""      # its stamp (`reason_key`)


@dataclass
class _Scan:
    junk: list[tuple[Path, str]] = field(default_factory=list)   # unmarked interstitial/login pages
    reuse: list[_Candidate] = field(default_factory=list)        # §2a — substantive description, zero LLM
    fetch: list[_Candidate] = field(default_factory=list)        # §2b — needs fetch + summary
    backoff: int = 0                                             # failed < retry_days ago; not selectable yet
    reason: list[_Candidate] = field(default_factory=list)       # described, then given a reason: read once for it
    held: int = 0                                                # never asked, or not now: their site (`SiteRecord`)
    sites: "SiteRecord | None" = None


def _saved_sort_key(fm: dict) -> str:
    """Oldest-imported first (R2): the user's own save date when the source
    export gave one (G99d ``saved_at``), else the ingest date."""
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    return str(fm.get("saved_at") or fm.get("created") or media.get("saved_at") or "")


#: Answers that asking again without cookies would only repeat: the site refused, the page is gone, or it sends a
#: reader in a redirect circle. Recorded once on the page and never asked for again (the ToS rail).
FINAL_STATUSES = frozenset({"blocked", "login_wall", "failed:http_404", "failed:http_410", "failed:TooManyRedirects"})


def _not_web(url: str) -> bool:
    """A bookmark of something that is no web page (``chrome-extension:``, ``file:``, ``place:``): nothing to fetch."""
    return urlparse(url or "").scheme not in ("http", "https")


def _in_fetch_backoff(fm: dict, today: date, retry_days: int) -> bool:
    """Whether this page is not asked for now: one whose answer is final (:data:`FINAL_STATUSES`) is never asked for
    again (the person's own agent may still read a refused one, ``reading_walls``), any other failure waits
    ``retry_days``."""
    status = str(fm.get("fetch_status") or "")
    if not status or status == "ok":
        return False
    if status in FINAL_STATUSES:
        return True
    try:
        attempted = date.fromisoformat(str(fm.get("fetch_attempted_at") or "")[:10])
    except ValueError:
        return False
    return (today - attempted).days < retry_days


#: Pages of one site that came with no words (it draws them in the browser) before the rest of that site waits too.
EMPTY_TRIES = 3


class SiteRecord:
    """What each site answered, read from the stamps on its pages (``fetch_status``), so nothing else is stored.

    Found live, 2026-12-11: a night's twenty reads were twenty pages of one site that sends no words without a browser,
    and the next nights held forty more of them; another site had refused 228 pages, one by one. So a site is not asked
    again while:

    * it refused more pages than it let Cicada read. One refusal is enough for a site never read; measured on a real
      memory, 62 of the 65 sites that refused a page never let one be read;
    * :data:`EMPTY_TRIES` of its pages came empty within the retry window, and more than were read. A few are tried again
      when those grow old, so a site that changes is read again;
    * it said "too many requests" during this run.
    """

    def __init__(self, today: date, retry_days: int) -> None:
        self.today, self.retry_days = today, retry_days
        self._read: Counter = Counter()
        self._refused: Counter = Counter()
        self._empty: Counter = Counter()
        self._busy: set[str] = set()

    @staticmethod
    def site(url: str) -> str:
        return (urlparse(url or "").hostname or "").lower().removeprefix("www.")

    def page(self, fm: dict) -> None:
        """Count one page's stamp."""
        status = str(fm.get("fetch_status") or "")
        if not status:
            return
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        if status != "failed:empty_body" or _in_fetch_backoff(fm, self.today, self.retry_days):
            self._count(self.site(str(media.get("url") or "")), status)

    def answered(self, url: str, status: str) -> None:
        """Count what a site answered during this run."""
        site = self.site(url)
        self._count(site, status)
        if status == "failed:http_429":
            self._busy.add(site)

    def _count(self, site: str, status: str) -> None:
        if status in ("ok", "failed:no_summary"):   # it sent words; a model made nothing of them
            self._read[site] += 1
        elif status in ("blocked", "login_wall"):
            self._refused[site] += 1
        elif status == "failed:empty_body":
            self._empty[site] += 1

    def held(self, url: str) -> bool:
        site = self.site(url)
        if not site:
            return False
        read = self._read[site]
        return (site in self._busy or self._refused[site] > read
                or (self._empty[site] >= EMPTY_TRIES and self._empty[site] > read))


def fetch_floor(settings, cap: int) -> int:
    """How much of a cycle's ``cap`` reading NEW pages is guaranteed.

    Reuse (a description the page already carries -> claim) is zero-network and
    zero-LLM; a fetch costs a page read plus a summary. They used to share one
    budget with reuse spent first, so a night with >= ``cap`` reuse candidates
    fetched nothing and a bank never past its reuse queue never read a new page
    (Track C). The floor is ``link_enrich_fetch_min_per_cycle`` when set, else
    half the cap (rounded up), clamped to ``[0, cap]``. It only ever *reserves*
    fetch slots that fetch candidates exist for — an idle fetch tier hands its
    slots back to reuse, so the total per night stays ``cap``.
    """
    raw = getattr(settings, "link_enrich_fetch_min_per_cycle", None)
    floor = (cap + 1) // 2 if raw is None else int(raw)
    return max(0, min(floor, cap))


def scan_backfill(memory_path: Path, settings, *, today: date | None = None) -> _Scan:
    """Classify every media page by what the backfill still owes it (R1/R2).

    Done = a ``describes`` claim exists. ``enrichment_attempted`` is NOT
    consulted: the in-cycle pass set it after a single failed fetch and never
    looked again — the third gap this backfill exists to close.
    """
    today = today or date.today()
    min_len = int(getattr(settings, "link_enrich_min_desc_len", 120) or 120)
    retry_days = int(getattr(settings, "link_enrich_fetch_retry_days", 30) or 30)
    sites = SiteRecord(today, retry_days)
    scan = _Scan(sites=sites)
    entities_dir = Path(memory_path) / "entities"
    if not entities_dir.exists():
        return scan
    for fp in sorted(entities_dir.glob("media-*.md")):
        try:
            parsed = markdown_parser.parse(fp)
        except Exception:
            continue
        fm = parsed.frontmatter or {}
        if fm.get("type") == "media":
            sites.page(fm)
        if fm.get("type") != "media" or fm.get("enrichment_status") == "junk":
            continue
        if lean_page(memory_path, fm):
            continue
        # R-LS19: a paper page is described by the arXiv/Crossref APIs
        # (`paper_metadata`), never by a page fetch of arxiv.org.
        from api.services.papers import is_paper

        if is_paper(fm):
            continue
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        url = str(media.get("url") or "")
        if _excluded_media(url, str(media.get("media_type") or "")):
            continue
        title = str(fm.get("name") or fp.stem)
        kind = classify_page(title, url)
        if kind is not None:
            scan.junk.append((fp, kind))
            continue
        try:
            claims = parse_claims(parsed.body, strict=True)
        except MalformedClaimsBlockError:
            continue  # the corruption guard owns this page; _append_claim would refuse it anyway
        reason = page_reason(memory_path, fm)
        if any(c.predicate == "describes" for c in claims):
            if needs_reason_read(fm, reason) and not _not_web(url) and not _in_fetch_backoff(fm, today, retry_days):
                episodes = fm.get("source_episodes") or []
                scan.reason.append(_Candidate(
                    path=fp, media_id=fp.stem, title=title, url=url, episode=str(episodes[0]) if episodes else "",
                    description="", sort_key=_saved_sort_key(fm), why=reason.text, why_key=reason_key(reason)))
            continue
        episodes = fm.get("source_episodes") or []
        cand = _Candidate(
            path=fp, media_id=fp.stem, title=title, url=url,
            episode=str(episodes[0]) if episodes else "",
            description=_claim_description(_extract_description_section(parsed.body), min_len),
            sort_key=_saved_sort_key(fm),
            why=reason.text if reason else "", why_key=reason_key(reason),
        )
        if _is_substantive(cand.description, min_len):
            scan.reuse.append(cand)
        elif _not_web(url):
            continue
        elif _in_fetch_backoff(fm, today, retry_days):
            scan.backoff += 1
        else:
            scan.fetch.append(cand)
    asked = len(scan.fetch) + len(scan.reason)
    scan.fetch = [c for c in scan.fetch if not sites.held(c.url)]
    scan.reason = [c for c in scan.reason if not sites.held(c.url)]
    scan.held = asked - len(scan.fetch) - len(scan.reason)
    for tier in (scan.reuse, scan.fetch, scan.reason):
        tier.sort(key=lambda c: (c.sort_key, c.media_id), reverse=READ_SAVED_PAGES)   # newest saves first (ruling 80)
    return scan


_H2_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_CLAIMS_FENCE_RE = re.compile(r"^```claims\s*$", re.MULTILINE)


def _upsert_description(body: str, text: str) -> str:
    """Set the body's ``## Description`` section to ``text`` (R3), touching
    nothing else — string surgery, not ``entity_body.render_sections``, which
    re-orders sections and would move the ```claims block. Replaces an
    existing section in place; otherwise inserts after ``## Summary`` (or at
    the top of the sections, or before the claims fence, or at the end)."""
    body = body or ""
    text = (text or "").strip()
    heads = list(_H2_RE.finditer(body))
    fence = _CLAIMS_FENCE_RE.search(body)
    fence_at = fence.start() if fence else len(body)

    def _section_end(i: int) -> int:
        nxt = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        return min(nxt, fence_at) if heads[i].start() < fence_at else nxt

    for i, h in enumerate(heads):
        if h.group(1).strip().lower() == "description":
            return (body[: h.end()] + "\n" + text + "\n\n" + body[_section_end(i):].lstrip("\n")).rstrip() + "\n"
    block = f"## Description\n{text}\n\n"
    for i, h in enumerate(heads):
        if h.group(1).strip().lower() == "summary":
            at = _section_end(i)
            return (body[:at].rstrip() + "\n\n" + block + body[at:].lstrip("\n")).rstrip() + "\n"
    at = heads[0].start() if heads and heads[0].start() < fence_at else fence_at
    return (body[:at].rstrip() + ("\n\n" if body[:at].strip() else "") + block + body[at:].lstrip("\n")).rstrip() + "\n"


def _stamp(fp: Path, **fields) -> None:
    parsed = markdown_parser.parse(fp)
    parsed.frontmatter.update(fields)
    markdown_parser.write(fp, parsed.frontmatter, parsed.body)


_ENGINE_FAILURES: tuple[type[BaseException], ...] = (engine_errors.EngineError,)


def _is_engine_failure(exc: BaseException) -> bool:
    """R9: an engine that cannot work is not a page that cannot be described."""
    if isinstance(exc, _ENGINE_FAILURES):
        return True
    try:
        from api.services.price_supplement import load_litellm
        litellm = load_litellm()

        return isinstance(exc, (litellm.exceptions.AuthenticationError, litellm.exceptions.NotFoundError))
    except Exception:
        return False


@dataclass
class BackfillReport:
    selected: int = 0
    reused: int = 0
    summarized: int = 0
    fetched: int = 0
    failed: int = 0
    skipped: int = 0
    reread: int = 0
    extracted: int = 0
    related: int = 0
    remaining: int = 0
    remaining_recon: int = 0
    deferred: int = 0
    held: int = 0
    answers: Counter = field(default_factory=Counter)   # what the pages that were not read answered (a status, no link)
    llm_calls: int = 0
    judge_calls: int = 0
    engine_aborted: str | None = None
    commit: str | None = None
    written_paths: list[str] = field(default_factory=list)
    manifest: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            k: getattr(self, k) for k in (
                "selected", "reused", "summarized", "fetched", "failed", "skipped", "reread",
                "extracted", "related", "remaining", "remaining_recon", "deferred", "held",
                "llm_calls", "engine_aborted", "commit",
            )
        }

    def touched(self, rel_path: str, line: str) -> None:
        if rel_path not in self.written_paths:
            self.written_paths.append(rel_path)
        if line not in self.manifest:
            self.manifest.append(line)


def progress_marker_path(memory_path: Path) -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "link_enrich" / f"{Path(memory_path).name}.json"


def write_progress_marker(memory_path: Path, report: BackfillReport) -> None:
    """R1: a report for humans/agents at ``$CICADA_HOME/link_enrich/<bank>.json``
    — outside the bank (a derived artifact is never tracked in a bank's git,
    TODO.md ruling 3). Nothing load-bearing reads it; the pages are the state."""
    try:
        path = progress_marker_path(memory_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Aware UTC (G114's convention for every stamp Cicada writes) — an
        # agent reading a naive local time cannot tell what zone it is in.
        payload = {"last_run": utc_now_iso(), **report.as_dict()}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as e:  # pragma: no cover - a marker must never fail a run
        logger.debug(f"link_enrich progress marker not written: {type(e).__name__}: {e}")


async def _commit_backfill(memory_path: Path, settings, report: BackfillReport, *, engine: str | None,
                           models_before: set[str]) -> str | None:
    """R7: one commit scoped to exactly the files this run wrote, authored by
    the models that ran — or ``cicada`` when none did (the G85 pattern)."""
    if not report.written_paths:
        return None
    authors: list[str]
    if report.llm_calls == 0:
        authors, engine_trailer = ["cicada"], None
    else:
        engine_trailer = engine or None
        if engine in engine_select.PLAN_ENGINES:
            from api.services import agent_engine

            # R-E22: the models the plan reported, else its configured model
            # — never an "unknown" author invented for a ChatGPT-plan default.
            authors = sorted(set(agent_engine.models_used()) - models_before) or [
                m for m in [engine_select.author_model(settings)] if m and m != "unknown"
            ]
        else:
            authors = [str(getattr(settings, "litellm_model", "") or "unknown")]
            judge = str(getattr(settings, "litellm_disambiguation_model", "") or "").strip()
            if report.judge_calls and judge and judge not in authors:
                authors.append(judge)
    message = git_service.build_commit_message(
        f"Link enrichment {date.today().isoformat()}", report.manifest, authors=authors, engine=engine_trailer,
    )
    try:
        await git_service.commit_paths(memory_path, message, sorted(report.written_paths))
        return (await git_service._run_git(memory_path, "rev-parse", "HEAD")).strip()
    except Exception as e:
        logger.warning(f"link enrichment commit skipped: {type(e).__name__}: {e}")
        return None


async def backfill(
    memory_path: Path,
    settings,
    *,
    limit: int | None = None,
    summarize_fn: ExcerptSummarizeFn | None = None,
    fetch_fn: FetchFn | None = None,
    recon_limit: int | None = None,
    extract_fn=None,
    match_fn=None,
    indexer_factory=None,
    engine: str | None = None,
    commit: bool = True,
    today: date | None = None,
) -> BackfillReport:
    """Describe + relate EXISTING media pages, newest saves first unless :data:`READ_SAVED_PAGES` is off (R1-R9).

    ``summarize_fn``/``fetch_fn`` ``None`` (the hermetic default) disables the
    §2b tier: the run is then zero-LLM and the commit is authored ``cicada``.
    ``sleep_cycle`` passes ``default_fetch`` (behind the connector gate) and
    ``_summarize_excerpt``; the maintenance endpoint passes both ungated.
    Every failure is recorded per page; this never raises.
    """
    memory_path = Path(memory_path)
    report = BackfillReport()
    if not bool(getattr(settings, "link_enrich_enabled", True)):
        return report
    today = today or date.today()
    today_s = today.isoformat()
    cap = int(limit if limit is not None else getattr(settings, "link_enrich_backfill_per_cycle", 20) or 20)
    from api.services import agent_engine

    models_before = set(agent_engine.models_used())

    scan = await asyncio.to_thread(scan_backfill, memory_path, settings, today=today)   # every saved page: off the loop

    # Junk first — free, never counts against the cap (R2), retired for good.
    for fp, kind in scan.junk:
        _stamp(fp, enrichment_attempted=True, enrichment_status="junk", fetch_status=f"skipped:{kind}",
               fetch_attempted_at=today_s)
        report.skipped += 1
        report.touched(f"entities/{fp.stem}.md", f"entities/{fp.stem}.md: skipped (source: n/a, trigger: sleep/link_enrichment)")

    def _describe(cand: _Candidate, text: str, authored_by: str) -> bool:
        """Land the ``describes`` claim; True when it was actually written.

        ``_append_claim`` refuses a page whose ```claims block went malformed
        between the scan and the write (the corruption guard owns it), or one
        that already carries the id. Neither is an enrichment: the page keeps
        its candidate status and the manifest never says ``enriched`` for it
        (Task 1 review L2) — a manifest line is a provenance record, not a
        hope.
        """
        claim = _build_describes_claim(cand.media_id, text, cand.episode, today_s, authored_by)
        if not _append_claim(cand.path, claim):
            logger.warning(f"link backfill: describes claim refused for {cand.media_id}; left as candidate")
            return False
        # Set the in-cycle marker too so ``_candidates`` stops re-selecting
        # this page (R1: the backfill never READS it, but it keeps it honest).
        _stamp(cand.path, enrichment_attempted=True)
        report.touched(
            f"entities/{cand.media_id}.md",
            f"entities/{cand.media_id}.md: enriched (source: {cand.episode or 'n/a'}, trigger: sleep/link_enrichment)",
        )
        return True

    # §2a reuse — zero LLM. R3: no model touched it, so the claim is authored
    # ``cicada`` (the in-cycle pass stamps ``litellm_model`` on a zero-LLM
    # reuse; the backfill does not repeat that inaccuracy).
    # Fetch keeps its floor when the tier can run at all (Track C): reuse is the
    # cheap side, so it yields the slots a waiting fetch candidate is owed.
    fetch_enabled = summarize_fn is not None and fetch_fn is not None
    reserved = min(len(scan.fetch), fetch_floor(settings, cap)) if fetch_enabled else 0
    for cand in scan.reuse[: max(0, cap - reserved)]:
        report.selected += 1
        if _describe(cand, cand.description, "cicada"):
            report.reused += 1
        else:
            report.failed += 1

    # §2b fetch + summarize — bounded by what is left of the cap, which reuse
    # cannot have taken below the floor above.
    model = str(getattr(settings, "litellm_model", "") or "unknown")
    if engine in engine_select.PLAN_ENGINES:
        model = engine_select.author_model(settings)
    for cand in scan.fetch:
        if summarize_fn is None or fetch_fn is None or report.engine_aborted or report.selected >= cap:
            break
        if scan.sites.held(cand.url):
            continue    # its site answered for it during this run: the slot goes to another site's page
        report.selected += 1
        try:
            result = await fetch_fn(cand.url, settings)
        except Exception as e:
            result = FetchResult(f"failed:{type(e).__name__}")
        scan.sites.answered(cand.url, result.status)
        _stamp(cand.path, fetch_status=result.status, fetch_attempted_at=today_s)
        # Honest manifest: a fetch stamp is not an enrichment. `_describe` adds
        # the `enriched` line only once a claim actually lands. The status
        # token's colon is safe for the history readers: ``git_service``
        # matches an entity's manifest line by its ``entities/<id>.md:``
        # prefix, not by an action-word regex.
        report.touched(f"entities/{cand.media_id}.md",
                       f"entities/{cand.media_id}.md: fetch {result.status} (source: {cand.episode or 'n/a'}, trigger: sleep/link_enrichment)")
        if result.status != "ok" or not result.text:
            report.failed += 1
            report.answers[result.status] += 1
            continue
        report.fetched += 1
        token = _SAVED_WHY.set(cand.why or None)
        try:
            summary = await summarize_fn(cand.title, result.text, cand.url, settings)
            # Counted only once a model actually answered (Task 1 review
            # M2): ``_commit_backfill`` keys the author and ``Cicada-Engine:``
            # trailers on this counter, and an engine that never ran (R9
            # abort below) authored nothing — the run's real writes (fetch
            # stamps, junk marks) are then ``cicada``'s, engine-less, exactly
            # like the G85 decay-only commit.
            report.llm_calls += 1
        except Exception as e:
            if _is_engine_failure(e):
                # R9: leave the page a candidate (its fetch_status is ``ok``,
                # which never backs off) and stop spending on a dead engine.
                # ``selected`` is decremented because this page was not
                # processed.
                report.engine_aborted = type(e).__name__
                logger.warning(f"link summarize engine failure: leaving pages unmarked: {type(e).__name__}: {e}")
                report.selected -= 1
                break
            # A page-level failure (malformed response, parse error) still
            # cost a model call — keep the attribution honest in that direction too.
            report.llm_calls += 1
            logger.warning(f"link summarize failed for {cand.media_id}: {type(e).__name__}: {e}")
            summary = None
        finally:
            _SAVED_WHY.reset(token)
        if cand.why_key:
            _stamp(cand.path, **{READ_FOR_KEY: cand.why_key})
        summary = (summary or "").strip()
        if len(summary) < MIN_SUMMARY_CHARS:
            _stamp(cand.path, fetch_status="failed:no_summary")
            report.failed += 1
            report.answers["failed:no_summary"] += 1
            continue
        parsed = markdown_parser.parse(cand.path)
        parsed.frontmatter["description_source"] = "summary"
        parsed.frontmatter["read_at"] = utc_now_iso()   # the card's "Read <day>" (owner, 2026-10-14)
        markdown_parser.write(cand.path, parsed.frontmatter, _upsert_description(parsed.body, summary))
        if _describe(cand, summary, model):
            report.summarized += 1
        else:
            report.failed += 1

    # Vision item 1: a described page the person later gave a reason for is read once for it.
    for cand in scan.reason:
        if summarize_fn is None or fetch_fn is None or report.engine_aborted or report.selected >= cap:
            break
        if scan.sites.held(cand.url):
            continue
        report.selected += 1
        outcome = await _read_for_reason(memory_path, cand, settings, report, summarize_fn=summarize_fn,
                                         fetch_fn=fetch_fn, model=model, today_s=today_s, sites=scan.sites)
        if outcome == "engine":
            report.selected -= 1
            break
        if outcome == "ok":
            report.reread += 1
        else:
            report.failed += 1

    # G102 recon (Task 2 wires the real thing).
    if not report.engine_aborted:
        await _run_recon(memory_path, settings, report, limit=recon_limit, extract_fn=extract_fn,
                         match_fn=match_fn, indexer_factory=indexer_factory, engine=engine, today=today)

    after = await asyncio.to_thread(scan_backfill, memory_path, settings, today=today)
    report.remaining = len(after.reuse) + len(after.fetch)
    report.deferred, report.held = after.backoff, after.held
    if commit:
        report.commit = await _commit_backfill(memory_path, settings, report, engine=engine, models_before=models_before)
    write_progress_marker(memory_path, report)
    logger.info(
        f"Link backfill: selected={report.selected} reused={report.reused} fetched={report.fetched} "
        f"summarized={report.summarized} failed={report.failed} skipped={report.skipped} "
        f"related={report.related} remaining={report.remaining} deferred={report.deferred} held={report.held}"
        + (f" ({', '.join(f'{k} {n}' for k, n in report.answers.most_common())})" if report.answers else "")
    )
    return report


async def _read_for_reason(memory_path: Path, cand: _Candidate, settings, report: BackfillReport, *, summarize_fn,
                           fetch_fn, model: str, today_s: str, sites: SiteRecord) -> str:
    """Read one described page again for the person's reason (see the module docstring): ``ok``, ``failed`` or
    ``engine`` (the engine cannot work — the page stays a candidate, unstamped). Stamped ``read_for`` otherwise, so a
    reason costs one read whatever the page answered."""
    rel = f"entities/{cand.media_id}.md"
    try:
        result = await fetch_fn(cand.url, settings)
    except Exception as e:
        result = FetchResult(f"failed:{type(e).__name__}")
    sites.answered(cand.url, result.status)
    if result.status != "ok":
        report.answers[result.status] += 1
    _stamp(cand.path, **{READ_FOR_KEY: cand.why_key}, fetch_status=result.status, fetch_attempted_at=today_s)
    report.touched(rel, f"{rel}: read for its reason, fetch {result.status} (source: {cand.episode or 'n/a'}, "
                        "trigger: sleep/link_enrichment)")
    if result.status != "ok" or not result.text:
        return "failed"
    report.fetched += 1
    token = _SAVED_WHY.set(cand.why)
    try:
        summary = await summarize_fn(cand.title, result.text, cand.url, settings)
        report.llm_calls += 1
    except Exception as e:
        if _is_engine_failure(e):
            report.engine_aborted = type(e).__name__
            parsed = markdown_parser.parse(cand.path)
            parsed.frontmatter.pop(READ_FOR_KEY, None)
            markdown_parser.write(cand.path, parsed.frontmatter, parsed.body)
            return "engine"
        report.llm_calls += 1
        logger.warning(f"link reason read failed for {cand.media_id}: {type(e).__name__}")
        summary = None
    finally:
        _SAVED_WHY.reset(token)
    summary = (summary or "").strip()
    if len(summary) < MIN_SUMMARY_CHARS:
        return "failed"
    parsed = markdown_parser.parse(cand.path)
    try:
        claims = parse_claims(parsed.body, strict=True)
    except MalformedClaimsBlockError:
        return "failed"
    new = _build_describes_claim(cand.media_id, summary, cand.episode, today_s, model)
    if any(c.id == new.id for c in claims):
        return "ok"   # the same words as before: nothing to supersede
    for old in claims:
        if old.predicate == "describes" and old.valid_to is None:
            old.valid_to = today_s
            old.superseded_by = new.id
    claims.append(new)
    fm = parsed.frontmatter
    body = write_claims(parsed.body, claims)
    if fm.get("description_source") == "summary" or not _is_substantive(
            _claim_description(_extract_description_section(body), MIN_SUMMARY_CHARS), MIN_SUMMARY_CHARS):
        # Cicada's own earlier summary gives way; a description the page itself gave stays (the claim carries the read).
        body = _upsert_description(body, summary)
        fm["description_source"] = "summary"
    fm["read_at"] = utc_now_iso()
    fm["enrichment_attempted"] = True
    markdown_parser.write(cand.path, fm, body)
    report.touched(rel, f"{rel}: enriched (source: {cand.episode or 'n/a'}, trigger: sleep/link_enrichment)")
    return "ok"


async def _run_recon(memory_path: Path, settings, report: BackfillReport, **kwargs) -> None:
    """G102 recon (``link_recon.run_recon``): batched extraction over the
    stored title+description → Stage-2 match → ``about`` claims → edges.
    Imported lazily — ``link_recon`` imports helpers back from this module —
    and wrapped because the driver's contract is that it never raises."""
    from api.services.link_recon import run_recon

    try:
        await run_recon(memory_path, settings, report, **kwargs)
    except Exception as e:  # the driver's contract: never raise
        logger.warning(f"link recon failed: {type(e).__name__}: {e}")
