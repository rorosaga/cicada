"""G136 — search everywhere, the server half: lexical + semantic retrieval.

What ``GET /search`` runs (in a threadpool — R6 §4.2 found it blocking the
event loop), and what MCP recall reads without re-deriving it (the G136
hand-off, landed with G140 Q-R1: ``lexical_entity_hits`` /
``claim_subject_hits`` are the keyword and claim legs in the exact shape
``mcp_tools.recall`` reads).

Two modes (round-3 design §3.2):

* ``prefix`` — the palette's per-keystroke pass. FTS5 only: it never builds
  a vector indexer, never embeds, never touches ``providers._EMBED_CACHE``
  (R3 P1: a typeahead must not run EmbeddingGemma per character). Budget
  p95 ≤ 50 ms at 2,000 entities / 1,500 episodes, pinned by
  ``test_search_latency.py``.
* ``hybrid`` — the idle pass. The same lexical legs fused by reciprocal rank
  with the stored vectors (ONE query embedding for every kind,
  ``SqliteVecIndexer.search_kinds``), plus claims as a third entity leg
  mapped to their subject (R3 P2). Budget 200 ms (G58).

Ranking inside a kind mirrors the app's ``QuickMatch`` (design §1.2) over the
fields the index holds — whole field > field prefix > word-start prefix, with
weights name 1.0 / alias 0.9 / keyword 0.7 / body 0.4 — so the palette's
local tier and its server tier never disagree about one name (G136 R7).

Rails: engine-free (no LLM anywhere in search); the query is never logged,
stored or sent to telemetry (K9); a missing or broken index degrades to the
``bank_index`` frontmatter cache and says so in ``index_state``, never a 500.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

from loguru import logger

from api.models.schemas import SearchHit, SearchResponse
from api.services import (bank_index, evidence, inbox_questions, inbox_service, markdown_parser, page_use, save_dates, search_index,
                          text_fold)
from api.services.claims import EVENT_PREDICATES, is_current, is_record, parse_claims, read_valid_to, unsure_note

KINDS = ("entity", "claim", "episode", "media", "inbox", "backlog")
#: Kinds served only when asked for by name, never part of "every kind" (`KINDS`, which `cicada find` and other
#: callers use as their default): pictures (vision item 3) and the words of added recordings (meaning index 2) —
#: ranked by meaning, never counted, hybrid only.
OPT_IN_KINDS = ("image", "file")
_ORDER = KINDS + OPT_IN_KINDS
_KIND_ALIASES = {
    "entity": "entity", "entities": "entity",
    "claim": "claim", "claims": "claim", "belief": "claim", "beliefs": "claim",
    "episode": "episode", "episodes": "episode", "conversation": "episode", "conversations": "episode",
    "media": "media", "source": "media", "sources": "media", "paper": "media", "papers": "media",
    "inbox": "inbox",
    "backlog": "backlog", "task": "backlog", "tasks": "backlog",
    "image": "image", "images": "image", "picture": "image", "pictures": "image",
    "file": "file", "files": "file", "recording": "file", "recordings": "file", "audio": "file", "video": "file",
}
MODES = ("prefix", "hybrid")
MAX_PER_KIND = 20
SNIPPET_CHARS = 160
RRF_K = 60
# Candidates read per kind before re-ranking and filtering (the archived
# tier, the media split, fusion), so a filter never starves a group.
CANDIDATE_FACTOR = 4
#: G259: content words a described query must share with a save's reason for the reason to vote (``_by_reason``).
REASON_WORDS = 2
# Inbox matches read before the visibility filter. An inbox is hundreds of
# items at most, so this is "all of them" in practice — and when it is not,
# the kind's total is omitted rather than guessed.
INBOX_SCAN = 200
# G150 (R-B25): backlog items read before the dropped-last re-rank — a
# project's backlog is hundreds of rows at most; past that the total is
# omitted rather than guessed, as the inbox's is.
BACKLOG_SCAN = 200
_TIERS = 5  # QuickMatch: score = Σ (5 − tier) × weight
#: G259: a query of at least this many words is a description, searched by its content words too (``_Ctx.described``).
DESCRIBED_WORDS = 4
#: Words that say where or how a thing was kept, never what it is about. In a description they are a hint: they never
#: have to match (the person names X for a post that was on Instagram), and a saved page from a site named gets a small
#: lift (:data:`PLATFORM_LIFT`), never a filter.
HINT_WORDS = frozenset("""
post posts saved save saves bookmark bookmarks bookmarked link links thing things something stuff
tweet tweets twitter instagram insta ig reel reels linkedin reddit tiktok pinterest youtube yt substack
""".split())
#: The site keys a named platform stands for (``reading_hosts.mark_key`` / the page's ``site``).
PLATFORM_WORDS = {
    "x": "x", "tweet": "x", "tweets": "x", "twitter": "x", "instagram": "instagram", "insta": "instagram",
    "ig": "instagram", "reel": "instagram", "reels": "instagram", "linkedin": "linkedin", "reddit": "reddit",
    "tiktok": "tiktok", "pinterest": "pinterest", "youtube": "youtube", "yt": "youtube", "substack": "substack",
}
PLATFORM_LIFT = 0.15


def parse_kinds(kinds: str | None, indexes: str | None = None) -> list[str]:
    """``kinds`` csv → canonical kinds, in the fixed group order.

    Accepts plural and palette names (``conversations``, ``beliefs``,
    ``sources``, ``papers``, …). The legacy ``indexes`` parameter — sent by
    ``APIClient.search`` as ``indexes=entities`` and never read before G136 —
    is honoured only when ``kinds`` is absent. Nothing recognised → today's
    behaviour, entities only.
    """
    raw = kinds if kinds is not None and kinds.strip() else (indexes or "")
    wanted = {_KIND_ALIASES.get(part.strip().lower()) for part in raw.split(",")}
    return [k for k in _ORDER if k in wanted] or ["entity"]


def described_terms(q: str) -> tuple[list[str], frozenset[str]]:
    """``(content words, platforms named)`` of a query: its folded words less function words and :data:`HINT_WORDS`, at
    most ``text_fold.MAX_TOKENS``, and the site keys its platform words name (``x`` counts only as a word of its own)."""
    words = text_fold.words(q)
    stop = text_fold.SUBJECT_STOPWORDS | text_fold.SPANISH_STOPWORDS | HINT_WORDS
    terms: list[str] = []
    for w in words:
        if len(w) < 3 or w in stop or w in terms or w.isdigit():
            continue
        terms.append(w)
        if len(terms) == text_fold.MAX_TOKENS:
            break
    return terms, frozenset(PLATFORM_WORDS[w] for w in words if w in PLATFORM_WORDS)


#: Words that say the person is after something they saved (a post, a reel, a bookmark), whatever site they name.
SAVED_WORDS = frozenset("""
saved bookmarked bookmark bookmarks post posts reel reels tweet tweets pin pinned
""".split())


#: 2026-12-05 — words that ask for what he did not like ("the poster I said was not for me"): then a save he rejected
#: ranks as any other; otherwise it ranks below every like.
_REJECT_WORDS = frozenset("dislike disliked rejected reject hate hated avoid".split())
_REJECT_PHRASES = ("not for me", "didn't like", "didnt like", "did not like", "don't like", "dont like", "do not like")


def asks_for_rejects(q: str | None) -> bool:
    """Does the query ask for a thing he marked "Not for me"?"""
    text = " ".join(str(q or "").lower().replace("\u2019", "'").split())
    return any(p in text for p in _REJECT_PHRASES) or bool(_REJECT_WORDS & set(text_fold.words(text)))


def is_reject(meta: dict | None) -> bool:
    """Is this indexed page a save he marked "Not for me" (``search_index``'s ``stance``)?"""
    return str((meta or {}).get("stance") or "") == "reject"


def asks_for_saved(q: str) -> bool:
    """G259: does the query ask for a thing the person saved ("a post I saved in X about …")? Then the best saved match
    answers it first (Find's top hit, recall's first page). The words are a hint about what it is, never a filter."""
    return bool(SAVED_WORDS & set(text_fold.words(q)))


def _platform_named(ctx: "_Ctx", meta: dict) -> bool:
    if not ctx.platforms:
        return False
    site = str(meta.get("site") or "").lower().removeprefix("www.")
    kind = str(meta.get("media_type") or "").lower()
    for key in ctx.platforms:
        if kind == key or site.split(".")[0] == key or (key == "x" and site in ("x.com", "twitter.com")):
            return True
    return False


def rrf_scores(*ranked_lists: list[dict], k: int = RRF_K, key: Callable[[dict], str | None] | None = None):
    """``(scores, first_hit_per_id)`` of reciprocal-rank fusion."""
    key = key or (lambda hit: hit.get("entity_id") or hit.get("id"))
    scores: dict[str, float] = {}
    keep: dict[str, dict] = {}
    for lst in ranked_lists:
        for rank, hit in enumerate(lst):
            hid = key(hit)
            if not hid:
                continue
            scores[hid] = scores.get(hid, 0.0) + 1.0 / (k + rank)
            keep.setdefault(hid, hit)
    return scores, keep


#: A page said most lately counts this much more in fused order than a quiet one (owner, 2026-11-06: what has come up
#: lately weighs more). It only reorders what the legs found, and confidence still ranks nothing. Rank scores are flat
#: (1/61 v 1/68 within one leg), so this moves a page ahead of those one leg put first, not ahead of pages two legs agree on.
LATELY_WEIGHT = 0.3


def lately_lift(lately: dict[str, float], named: Iterable[str]) -> dict[str, float]:
    """``lately`` with a page the query names counted a full lift above its own: nothing unnamed can overtake it (150 names
    on a real clone, 9 lost first place without this), and of two pages sharing the name, the one said lately leads."""
    return {**lately, **{ref: 1.0 + lately.get(ref, 0.0) for ref in named}}


def rrf_fuse(*ranked_lists: list[dict], k: int = RRF_K, key: Callable[[dict], str | None] | None = None,
             lately: dict[str, float] | None = None) -> list[dict]:
    """Reciprocal-rank fusion: score(id) = Σ 1/(k + rank), first-seen hit kept, times ``1 + LATELY_WEIGHT x lately[id]``
    with ``lately`` (:func:`page_use.lately_of`, :func:`lately_lift`).

    The one reciprocal-rank fusion: ``/search`` and MCP recall
    (``mcp_tools._rrf_fuse`` is this function, G140 Q-R1).
    """
    scores, keep = rrf_scores(*ranked_lists, k=k, key=key)
    if lately:
        scores = {h: v * (1.0 + LATELY_WEIGHT * lately.get(h, 0.0)) for h, v in scores.items()}
    return [keep[h] for h in sorted(scores, key=lambda h: -scores[h])]


def _fuse(*key_lists: list[str]) -> tuple[list[str], dict[str, float]]:
    scores, _ = rrf_scores(*[[{"id": key} for key in keys] for keys in key_lists])
    return sorted(scores, key=lambda h: -scores[h]), scores


def _dedupe(keys: Iterable) -> list:
    seen: set = set()
    out = []
    for key in keys:
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def quick_score(tokens: list[str], fields: Iterable[tuple[str, float, str]]) -> tuple[float, str]:
    """QuickMatch's score over the fields the server holds (design §1.2).

    Per token, the best of: the whole field equals the query (tier 0), the
    field starts with the token (1), a word in the field starts with it (2) —
    the tiers an FTS prefix match can witness. Initials and mid-word
    substrings (QuickMatch tiers 3–4) have no index behind them server-side
    (G136 R7); the app's local tier covers them. A token FTS matched that no
    short field shows was matched in the body, and is credited as a body
    word-start, (5 − 2) × 0.4. Returns the score and the label of the field
    that contributed most.
    """
    folded = [(text_fold.fold(t), w, label) for t, w, label in fields if t]
    whole = " ".join(tokens)
    total, best_pts, best_label = 0.0, -1.0, "body"
    for tok in tokens:
        pts, label = (_TIERS - 2) * 0.4, "body"
        for text, weight, flabel in folded:
            words = text_fold.words(text)
            if text == tok or " ".join(words) == whole:
                tier = 0
            elif text.startswith(tok):
                tier = 1
            elif any(w.startswith(tok) for w in words):
                tier = 2
            else:
                continue
            if (_TIERS - tier) * weight > pts:
                pts, label = (_TIERS - tier) * weight, flabel
        total += pts
        if pts > best_pts:
            best_pts, best_label = pts, label
    return total, best_label


def snippet_window(text: str | None, tokens: list[str], limit: int = SNIPPET_CHARS) -> tuple[str, list[list[int]]]:
    """A ≤ ``limit``-character window of ``text`` (whitespace collapsed)
    around the first match, ``…`` where it was cut, and the match offsets
    INTO THE SNIPPET — the exact string the row renders."""
    flat = " ".join((text or "").split())
    if not flat:
        return "", []
    spans = text_fold.match_offsets(flat, tokens)
    if len(flat) <= limit:
        return flat, spans
    first = spans[0][0] if spans else 0
    start = max(0, first - limit // 3)
    if start > 0:
        space = flat.find(" ", start)
        if 0 <= space < first:
            start = space + 1  # never open mid-word: a cut word would read as a word start
    end = min(len(flat), start + limit)
    if end < len(flat):
        cut = flat.rfind(" ", start, end)
        if cut > first:
            end = cut
    snippet = ("…" if start > 0 else "") + flat[start:end] + ("…" if end < len(flat) else "")
    return snippet, text_fold.match_offsets(snippet, tokens)


# --- per-request context ----------------------------------------------------------


@dataclass
class _Ctx:
    memory_path: Path
    reader: search_index.Reader | None
    q: str
    tokens: list[str]
    kinds: list[str]
    per_kind: int
    mode: str
    legs: dict[str, list[dict]] | None = None
    live_claims: dict[str, dict] = field(default_factory=dict)
    unchanged_pages: dict[str, bool] = field(default_factory=dict)
    terms: list[str] = field(default_factory=list)
    platforms: frozenset[str] = frozenset()

    @property
    def match(self) -> str:
        return search_index.match_expression(self.tokens)

    @property
    def described(self) -> bool:
        """G259: a thing described in a sentence ("a post I saved about …"), not a name typed. Every word at once
        (``match``) finds almost nothing then, so the idle pass also ranks by its content words, any of them."""
        return self.mode == "hybrid" and len(self.terms) >= 2 and len(text_fold.words(self.q)) >= DESCRIBED_WORDS

    @property
    def matches(self) -> list[str]:
        """The lexical match expressions, in rank order: every word, then (a described thing) any content word."""
        out = [self.match] if self.tokens else []
        if self.described:
            any_term = " OR ".join(f'"{t}"*' for t in self.terms)
            if any_term not in out:
                out.append(any_term)
        return out

    @property
    def split_media(self) -> bool:
        return "media" in self.kinds

    @property
    def recent_first(self) -> bool:
        return self.mode == "prefix"


def _vector_legs(ctx: _Ctx, embed_fn) -> dict[str, list[dict]] | None:
    """The stored-vector legs, one embed for all of them; ``None`` when no
    vector index answers (then hybrid honestly reports ``mode: lexical``)."""
    want: dict[str, int] = {}
    if "entity" in ctx.kinds or "media" in ctx.kinds:
        want["entities"] = ctx.per_kind * 2
    if "claim" in ctx.kinds:
        want["claims"] = ctx.per_kind * 2
    if "episode" in ctx.kinds:
        want["episodes"] = ctx.per_kind * 2
    indexer = None
    try:
        from api.services.vector_index import SqliteVecIndexer

        indexer = SqliteVecIndexer(ctx.memory_path, embed_fn=embed_fn) if embed_fn else SqliteVecIndexer(ctx.memory_path)
        legs = indexer.search_kinds(ctx.q, want)
    except Exception as exc:  # never the query text in a log (K9)
        from api.services import embedding_health

        embedding_health.say_leg_lost("search", exc)

        kind = embedding_health.classify(exc)
        if kind:  # the embedder failed: say so where the person looks, not only in a debug line
            embedding_health.record(ctx.memory_path, getattr(indexer, "model_name", None), kind)
        return None
    return legs if any(legs.values()) else None


def _stem(row: dict) -> str:
    return Path(str((row.get("metadata") or {}).get("file_path") or "")).stem


def _belongs(is_media: bool, kind: str, split_media: bool) -> bool:
    """Which group a page lands in: media pages are their own group only
    when ``media`` was asked for; otherwise they are entities (the pre-G136
    ``/search`` returned every page as an entity, and ``kinds=entity`` keeps
    doing so). A page is reported once."""
    return is_media if kind == "media" else (not is_media or not split_media)


# --- pages: entities and media ------------------------------------------------------


@dataclass
class _Page:
    doc: search_index.Doc
    score: float
    label: str
    sort: tuple = ()
    reason: str | None = None  # the claim text, when reached through a claim
    piece: int | None = None  # the row of `tail` that matched, when the words are past the page's own row


def _page_fields(meta: dict) -> list[tuple[str, float, str]]:
    return [
        (meta.get("name", ""), 1.0, "name"),
        *[(a, 0.9, "alias") for a in [*meta.get("aliases", []), *meta.get("authors", [])]],
        *[(t, 0.7, "keyword") for t in [*meta.get("tags", []), meta.get("site", ""), meta.get("channel", "")]],
    ]


def _page(doc: search_index.Doc, tokens: list[str], bm: float = 0.0) -> _Page:
    score, label = quick_score(tokens, _page_fields(doc.meta))
    meta = doc.meta
    return _Page(doc, score, label, (meta.get("status") == "archived", -score, bm, str(meta.get("name", "")).casefold()))


def _page_hit(page: _Page, tokens: list[str], score: float, snippet_src: str, kind: str) -> SearchHit:
    meta = page.doc.meta
    snippet, offsets = snippet_window(snippet_src, tokens)
    if meta.get("type") == "media":
        authors = meta.get("authors") or []
        # G259: who posted a saved post, once a read recorded it (``media.channel``), beside its site.
        byline = " · ".join(x for x in (str(meta.get("channel") or "").strip(), str(meta.get("site") or "").strip()) if x)
        subtitle = (", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")) if authors else (byline or None)
    elif page.reason:
        subtitle = page.reason
    elif page.label == "alias":
        subtitle = next((a for a in meta.get("aliases", []) if text_fold.match_offsets(a, tokens)), None)
    else:
        subtitle = None
    return SearchHit(
        id=page.doc.ref,
        name=meta.get("name") or page.doc.ref,
        type=meta.get("type") or "concept",
        status=meta.get("status") or "active",
        confidence=float(meta.get("confidence") or 0.0),
        score=score,
        snippet=snippet,
        kind=kind,
        subtitle=subtitle,
        snippet_offsets=offsets,
        matched_field=page.label,
        origin=meta.get("origin") or None,
        timestamp=save_dates.said_stamp(meta.get("origin"), meta.get("saved_at")),
    )


_TABLE_KIND = {"ent": "entity", "med": "media"}


def _lexical_pages(ctx: _Ctx, tables: list[str]) -> list[_Page]:
    """Entity or media pages, QuickMatch-ranked, archived last, dropped never
    (``dropped`` = user-dismissed, never resurfaced)."""
    rows: list[tuple[int, float]] = []
    seen: set[int] = set()
    limit, full = ctx.per_kind * CANDIDATE_FACTOR, False
    for match in ctx.matches:
        for table in tables:
            found = ctx.reader.ranked(table, match, limit)
            full = full or len(found) == limit
            for d, bm in found:
                if d not in seen:
                    seen.add(d)
                    rows.append((d, bm))
    pieces = _late_pages(ctx, tables, rows)
    if full:
        # The list is cut at its limit before names reorder it, and a page past the cut has no vote in the fusion: nor has
        # a late page whose fact lands there, whatever word its name shares with the query.
        inside = {d for d, _ in sorted(rows, key=lambda r: r[1])[:len(seen)]} | seen
        rows = [r for r in rows if r[0] in inside]
    docs = ctx.reader.docs([d for d, _ in rows])
    # G259: a described thing ranks names by its content words only: "post" or "saved" in a sentence never makes a
    # stand-in name ("Post by @x", "Instagram post") an exact hit, nor a page a read gave its real title a miss.
    named_by = ctx.terms if ctx.described else ctx.tokens
    pages = [_page(docs[d], named_by, bm) for d, bm in rows if d in docs and docs[d].meta.get("status") != "dropped"]
    for page in pages:
        page.piece = pieces.get(page.doc.id)
    pages.sort(key=lambda p: p.sort)
    return pages


def _fact_holds(meta: dict, piece: str, words: list[str]) -> int:
    """The most of ``words`` (as word starts) one line of ``piece`` holds together with its page's names."""
    names = text_fold.words(" ".join([str(meta.get("name") or ""), *meta.get("aliases", [])]))
    best = 0
    for line in piece.split("\n"):
        said = {*names, *text_fold.words(line)}
        best = max(best, sum(any(s.startswith(w) for s in said) for w in words))
    return best


def _late_pages(ctx: _Ctx, tables: list[str], rows: list[tuple[int, float]]) -> dict[int, int]:
    """G288: put the pages whose words are past their own row (a long page's later facts, ``Reader.tails``) into ``rows``,
    and return ``{doc_id: the piece that matched}``.

    A long page holds nearly every word somewhere, so it must not win by being long: it is found where a piece holds the
    words, and it goes ahead only of pages that hold FEWER of them than its best single fact does with the page's names
    (:func:`_fact_holds`; counted over the piece, eight unrelated facts outranked the right page). Pages found by their own
    row keep their order among themselves, so a search that already found its page finds it in the same place unless a
    late fact says more of what was asked."""
    words = ctx.terms if ctx.described else ctx.tokens
    kinds = tuple(_TABLE_KIND[t] for t in tables)
    pieces: dict[int, int] = {}
    for match in ctx.matches:
        for d, piece, _bm in ctx.reader.tails(match, words, kinds, ctx.per_kind * CANDIDATE_FACTOR):
            pieces.setdefault(d, piece)
    if not pieces:
        return {}
    held = ctx.reader.words_held("tail", list(pieces.values()), words)
    pieces = {d: p for d, p in pieces.items() if held.get(p, 0) >= min(REASON_WORDS, len(words))}
    docs = ctx.reader.docs(list(pieces))
    late = {p: _fact_holds(docs[d].meta, ctx.reader.tail_text(p), words) for d, p in pieces.items() if d in docs}
    rows.sort(key=lambda r: r[1])
    own: dict[int, int] = {}
    for table in tables:
        own.update({r >> search_index.ROW_BITS: n for r, n in ctx.reader.words_held(
            table, [d << search_index.ROW_BITS for d, _ in rows], words).items()})
    pieces = {d: p for d, p in pieces.items() if late.get(p, 0) > own.get(d, 0)}
    # Each page's place by its own row, then the place its late fact earns: ahead of the first page holding fewer words.
    # Equal scores share a place, so their names still order them (`_page`).
    first = {bm: i for i, (_, bm) in reversed(list(enumerate(rows)))}
    place = {d: (first[bm], 1, 0) for d, bm in rows}
    for n, (d, piece) in enumerate(sorted(pieces.items(), key=lambda kv: -late[kv[1]])):
        ahead_of = next((i for i, (e, _) in enumerate(rows) if e != d and own.get(e, 0) < late[piece]), len(rows))
        place[d] = min(place.get(d, (ahead_of, 0, n)), (ahead_of, 0, n))
    order = {p: float(i) for i, p in enumerate(sorted(set(place.values())))}
    rows[:] = [(d, order[p]) for d, p in place.items()]
    return pieces


def _by_reason(ctx: _Ctx, kind: str, lexical: list[_Page]) -> list[str]:
    """G259: the saves whose reason, in the person's own words, shares at least :data:`REASON_WORDS` of a described
    query's content words, ranked by bm25 over the reasons column alone (a rare shared word outweighs a common one):
    its own vote, so a save stays found by why it was kept however long the page a read gave it grows (a long
    description dilutes both its vector and its keyword rank)."""
    if kind != "media" or not ctx.described:
        return []
    terms = set(ctx.terms)
    expr = "aliases : (" + " OR ".join(f'"{t}"' for t in ctx.terms) + ")"   # whole words: "cool" is not "coolify"
    try:
        rows = ctx.reader.ranked("med", expr, ctx.per_kind * CANDIDATE_FACTOR)
    except Exception:  # noqa: BLE001 - an expression FTS5 refuses is no vote, never a failed search
        return []
    docs = ctx.reader.docs([d for d, _ in rows])
    out = []
    for d, _bm in rows:
        doc = docs.get(d)
        reason = str((doc.meta.get("reason") if doc else "") or "")
        if reason and len(terms & set(text_fold.words(reason))) >= REASON_WORDS:
            out.append(doc.ref)
    return out


def _pages_kind(ctx: _Ctx, kind: str, lexical: list[_Page], claims: list["_Claim"]) -> list[SearchHit]:
    vec: list[str] = []
    for row in (ctx.legs or {}).get("entities", []):
        meta = row.get("metadata") or {}
        if _belongs(meta.get("type") == "media", kind, ctx.split_media) and meta.get("status") != "dropped":
            vec.append(str(meta.get("entity_id") or ""))
    # The claim leg (R3 P2) is LEXICAL in both modes (G136 R9): current claims
    # whose words match, mapped to the page they are about. A vector leg
    # always returns k neighbours, so a semantic claim leg would give every
    # page with nearby claims a second always-present semantic vote on top of
    # the entity vectors — in a one-claim fixture it put that claim's subject
    # above the only true semantic match. Vector claims still rank the
    # `claim` group itself.
    via_claim: list[str] = []
    reasons: dict[str, str] = {}
    if kind in ("entity", "media"):
        # G259: a saved thing is found by what its claims say too (a read's or a watch's ``describes``).
        for c in claims:
            if _votes_for_subject(c.hit) and c.hit.subject_id:
                via_claim.append(c.hit.subject_id)
                reasons.setdefault(c.hit.subject_id, c.hit.name)
        via_claim = _dedupe(via_claim)
    keys = [p.doc.ref for p in lexical]
    if ctx.legs is not None:
        order, scores = _fuse(keys, _dedupe(vec), via_claim, _by_reason(ctx, kind, lexical))
        lately = lately_lift(page_use.lately_of(ctx.memory_path, scores), [p.doc.ref for p in lexical if p.label in ("name", "alias")])
        scores = {ref: v * (1.0 + LATELY_WEIGHT * lately.get(ref, 0.0)) for ref, v in scores.items()}
        if ctx.platforms and kind == "media":
            # G259: the platform the person names is a hint, never a filter.
            named = {p.doc.ref for p in lexical if _platform_named(ctx, p.doc.meta)}
            named |= {ref for ref, doc in ctx.reader.docs_by_ref(("media",), [r for r in scores if r not in named]).items()
                      if _platform_named(ctx, doc.meta)}
            scores = {ref: v * (1.0 + PLATFORM_LIFT) if ref in named else v for ref, v in scores.items()}
        order = sorted(scores, key=lambda ref: -scores[ref])
    else:
        # Prefix mode keeps the exact-name hit on top: lexical order first,
        # pages reached only through one of their claims after it.
        order, scores = _dedupe([*keys, *via_claim]), {p.doc.ref: p.score for p in lexical}
    pages = {p.doc.ref: p for p in lexical}
    missing = [ref for ref in order[: ctx.per_kind * 2] if ref not in pages]
    if missing:
        allowed = tuple(k for k in ("entity", "media") if _belongs(k == "media", kind, ctx.split_media))
        for ref, doc in ctx.reader.docs_by_ref(allowed, missing).items():
            if doc.meta.get("status") != "dropped":
                label = "claim" if ref in reasons else "semantic"
                pages[ref] = _Page(doc, scores.get(ref, 0.0), label, reason=reasons.get(ref))
    # Archived pages rank below every live one in every mode — the fallback
    # tier `search_entities` already gives them (vector_index.py:345-373) —
    # and the tier is applied BEFORE the cut, so an archived neighbour never
    # displaces a live page from the group.
    ranked = [pages[ref] for ref in order if ref in pages]
    # 2026-12-05: a save he marked "Not for me" ranks below every like, unless the query asks for what he didn't like.
    keep_rejects = asks_for_rejects(ctx.q)
    ranked.sort(key=lambda p: (p.doc.meta.get("status") == "archived", not keep_rejects and is_reject(p.doc.meta)))
    chosen = ranked[: ctx.per_kind]
    bodies = {
        **ctx.reader.column("ent", "body", [p.doc.id for p in chosen if p.doc.kind == "entity"]),
        **ctx.reader.column("med", "body", [p.doc.id for p in chosen if p.doc.kind == "media"]),
    }
    hits = []
    for page in chosen:
        src = page.doc.meta.get("summary", "")
        body = bodies.get(page.doc.id, "")
        if page.doc.kind == "media":
            src = _media_snippet_source(page.doc.meta, body, ctx.tokens + ctx.terms)
        elif not text_fold.match_offsets(src, ctx.tokens) and text_fold.match_offsets(body, ctx.tokens):
            src = body  # the snippet shows where the words are
        if page.piece is not None:
            # G288: the late fact itself, the line of the piece holding most of the words.
            words = ctx.terms if ctx.described else ctx.tokens
            src = max(ctx.reader.tail_text(page.piece).split("\n"),
                      key=lambda ln: sum(bool(text_fold.match_offsets(ln, [w])) for w in words))
        hits.append(_page_hit(page, ctx.tokens + [t for t in ctx.terms if t not in ctx.tokens], scores.get(page.doc.ref, page.score), src, kind))
    return hits


#: A saved page's own summary line, which only says it was saved (``media_ingestor._entity_body``, then and now).
_SAVED_LINE = re.compile(r"^(?:## Summary\s*)?(?:Saved(?: from [\w.-]+| \w[\w-]* \u2014 [^\n]*)?|From a feed(?: on [\w.-]+)?)\.?\s*$",
                         re.MULTILINE)


def _media_snippet_source(meta: dict, body: str, tokens: list[str]) -> str:
    """G259: what a saved thing's row shows. The post's own words or the person's reason, wherever the query matched;
    else the first of them there is. Never the line that only says it was saved, and never a section heading."""
    prose = _SAVED_LINE.sub("", body or "")
    prose = re.sub(r"(?m)^#+ .*$", "", prose)
    prose = " ".join(prose.split())
    reason = str(meta.get("reason") or "")
    summary = str(meta.get("summary") or "")
    if _SAVED_LINE.fullmatch(summary.strip()):
        summary = ""
    for text in (prose, reason, summary):
        if text and text_fold.match_offsets(text, tokens):
            return text
    return prose or reason or summary


# --- claims ---------------------------------------------------------------------------


@dataclass
class _Claim:
    hit: SearchHit
    sort: tuple = ()


def _votes_for_subject(hit: SearchHit) -> bool:
    """Page relevance is not a current-belief assertion (G141)."""
    return is_current(hit) or bool(hit.event_status and not hit.superseded_by)


def _is_history(payload: dict) -> bool:
    """History remains searchable; every non-current claim ranks after current ones."""
    return not is_current(payload)


def _live_claim(ctx: _Ctx, subject: search_index.Doc, claim_id: str):
    """Recheck a candidate against markdown even while FTS rebuilds. One read per page."""
    if subject.ref not in ctx.live_claims:
        try:
            parsed = markdown_parser.parse(ctx.memory_path / "entities" / f"{subject.ref}.md")
            ctx.live_claims[subject.ref] = ({} if parsed.frontmatter.get("status") == "dropped" else
                                          {c.id: c for c in parse_claims(parsed.body) if not is_record(c)})
        except Exception:
            ctx.live_claims[subject.ref] = {}
    return ctx.live_claims[subject.ref].get(claim_id)


def _candidate_claim(ctx: _Ctx, subject: search_index.Doc, claim_id: str, text: str, payload: dict):
    """Indexed validity is trustworthy while the source's stamp still matches."""
    if subject.ref not in ctx.unchanged_pages:
        try:
            stamp = (ctx.memory_path / "entities" / f"{subject.ref}.md").stat()
            ctx.unchanged_pages[subject.ref] = subject.stamp == (stamp.st_mtime_ns, stamp.st_size)
        except OSError:
            ctx.unchanged_pages[subject.ref] = False
    if ctx.unchanged_pages[subject.ref]:
        return text, payload
    live = _live_claim(ctx, subject, claim_id)
    return (live.text, search_index.claim_payload(live)) if live is not None else None


def _claim_hit(subject: search_index.Doc, text: str, payload: dict, tokens: list[str], score: float, label: str) -> SearchHit:
    snippet, offsets = snippet_window(text, tokens)
    event = payload.get("predicate") in EVENT_PREDICATES
    ev = payload.get("evidence") or {}
    is_span = ev.get("kind") not in (None, "reasoning") and int(ev.get("start", -1)) >= 0
    return SearchHit(
        id=str(payload.get("id") or ""),
        name=text,
        type=subject.meta.get("type") or "concept",
        status=subject.meta.get("status") or "active",
        confidence=float(payload.get("confidence") or 0.0),
        score=score,
        snippet=snippet,
        kind="claim",
        subtitle=subject.meta.get("name") or subject.ref,
        snippet_offsets=offsets,
        matched_field=label,
        subject_id=subject.ref,
        episode_id=(ev.get("episode") or None) if is_span else None,
        start=int(ev["start"]) if is_span else None,
        end=int(ev["end"]) if is_span else None,
        hash=(ev.get("hash") or None) if is_span else None,
        evidence_kind=ev.get("kind") or None,
        valid_from=payload.get("valid_from") or None,
        # Preserve closures on events too. An elapsed stated end is shown
        # without waiting for expiry to write the same close into the page.
        valid_to=read_valid_to(payload),
        superseded_by=payload.get("superseded_by") or None,
        unsure=(payload.get("unsure") or None) if unsure_note(payload) else None,
        event_status=(payload.get("status") or None) if event else None,
        event_day=(payload.get("valid_from") or None) if event else None,
    )


def _lexical_claims(ctx: _Ctx) -> list[_Claim]:
    """Current claims first, history after (R3 P4: a superseded claim is
    shown, as "was X until <date>", never hidden and never ranked above
    what is true now)."""
    rows, seen_rows = [], set()
    for match in ctx.matches:
        for row in ctx.reader.claims(match, ctx.per_kind * CANDIDATE_FACTOR):
            if row[0] not in seen_rows:
                seen_rows.add(row[0])
                rows.append(row)
    subjects = ctx.reader.docs([doc_id for _, doc_id, *_ in rows])
    out: list[_Claim] = []
    for _rowid, doc_id, bm, text, payload in rows:
        subject = subjects.get(doc_id)
        if subject is None or not payload.get("id"):
            continue
        candidate = _candidate_claim(ctx, subject, payload["id"], text, payload)
        if candidate is None:
            continue
        text, payload = candidate
        fields = [
            (text, 1.0, "name"),
            (subject.meta.get("name", ""), 0.9, "alias"),
            (f"{payload.get('predicate', '')} {payload.get('object', '')}", 0.7, "keyword"),
        ]
        score, label = quick_score(ctx.tokens, fields)
        out.append(_Claim(_claim_hit(subject, text, payload, ctx.tokens, score, label),
                          (_is_history(payload), -score, bm)))
    out.sort(key=lambda c: c.sort)
    return out


def _claim_order(ctx: _Ctx, lexical: list[_Claim]) -> tuple[list[str], dict[str, float]]:
    keys = [c.hit.id for c in lexical]
    if ctx.legs is None:
        return keys, {c.hit.id: c.hit.score for c in lexical}
    vec = [str((row.get("metadata") or {}).get("claim_id") or "") for row in ctx.legs.get("claims", [])]
    return _fuse(keys, _dedupe(vec))


def _claims_kind(ctx: _Ctx, lexical: list[_Claim], order: list[str], scores: dict[str, float]) -> list[SearchHit]:
    hits = {c.hit.id: c.hit for c in lexical}
    missing = [cid for cid in order[: ctx.per_kind] if cid not in hits]
    if missing:
        rows = ctx.reader.claims_by_id(missing)
        subjects = ctx.reader.docs([doc_id for doc_id, _t, _p in rows.values()])
        for cid, (doc_id, text, payload) in rows.items():
            if doc_id in subjects:
                candidate = _candidate_claim(ctx, subjects[doc_id], cid, text, payload)
                if candidate is not None:
                    hits[cid] = _claim_hit(subjects[doc_id], *candidate, ctx.tokens, 0.0, "semantic")
    ranked = [hits[cid] for cid in order if cid in hits]
    # History after every current claim in every mode (G136 R10), applied
    # BEFORE the cut: fusion alone ties a lexical-only superseded claim with
    # the first semantic neighbour, since vector claims are current-only.
    ranked.sort(key=lambda h: not is_current(h))
    chosen = ranked[: ctx.per_kind]
    for hit in chosen:
        hit.score = scores.get(hit.id, hit.score)
    return chosen


# --- episodes ---------------------------------------------------------------------------


@dataclass
class _Episode:
    doc: search_index.Doc
    label: str
    passage: tuple[int, int, int] | None = None  # (rowid, start, end) of the best matching passage


def _lexical_episodes(ctx: _Ctx) -> list[_Episode]:
    """One row per episode: title matches first (the strongest field), then
    passage matches — newest-written first in prefix mode, bm25 in hybrid."""
    limit = ctx.per_kind * CANDIDATE_FACTOR
    heads, passages = [], []
    for match in ctx.matches:
        heads += ctx.reader.ranked("epi", match, limit, recent_first=ctx.recent_first)
        passages += ctx.reader.passages(match, limit * 4, recent_first=ctx.recent_first)
    best: dict[int, tuple[int, int, int]] = {}
    for rowid, doc_id, s, e, _ in passages:
        best.setdefault(doc_id, (rowid, s, e))
    titled = {d for d, _ in heads}
    order = _dedupe([d for d, _ in heads] + [d for _, d, *_ in passages])[:limit]
    docs = ctx.reader.docs(order)
    return [_Episode(docs[d], "name" if d in titled else "body", best.get(d)) for d in order if d in docs]


def _line_span(text: str, s: int, e: int, tokens: list[str]) -> tuple[int, int]:
    """The line of passage ``text[s:e]`` holding the first match, as absolute
    offsets: a tighter highlight than the whole passage, and still a span
    whose ``text[start:end]`` contains the match (design §3.10)."""
    passage = text[s:e]
    spans = text_fold.match_offsets(passage, tokens)
    if not spans:
        return s, e
    at = spans[0][0]
    lo = passage.rfind("\n", 0, at) + 1
    hi = passage.find("\n", at)
    return s + lo, s + (hi if hi != -1 else len(passage))


def _locate_chunk(rows: list[tuple[int, int, int, str]], chunk: str) -> tuple[int, int] | None:
    """The passage holding a vector chunk, found EXACTLY: passages tile the
    body, so the body is their concatenation, and a chunk
    (``vector_index._chunk_episode_body``, a stripped slice of that body) is
    found with ``str.find`` — never fuzzy (G118 R5)."""
    head = (chunk or "").strip()[:200]
    if not head:
        return None
    at = "".join(t for *_, t in rows).find(head)
    if at == -1:
        return None
    return next(((s, e) for _r, s, e, _t in rows if s <= at < e), None)


def _episode_hit(ctx: _Ctx, ep: _Episode, score: float, chunk: str = "") -> SearchHit:
    meta = ep.doc.meta
    lo = ep.doc.id << search_index.ROW_BITS
    start = end = kind = None
    words = ctx.tokens + [t for t in getattr(ctx, "terms", ()) if t not in ctx.tokens]
    if ep.passage is not None:
        rowid, s, e = ep.passage
        # Passages tile the body from 0, so passages 1..rowid ARE body[:e].
        text = "".join(t for *_, t in ctx.reader.episode_passages(ep.doc.id, until=rowid))
        start, end = _line_span(text, s, e, words)
        if meta.get("site") or meta.get("evidence_kind") == evidence.SAVE_KIND:
            # G259: a save's filing lines are never its row's words; what follows them is, or nothing.
            head = _record_head_end(text)
            if start < head:
                start, end = (head, min(len(text), head + SNIPPET_CHARS * 2)) if head < len(text) else (None, None)
        src = text[start:end] if start is not None else ""
    else:
        rows = ctx.reader.episode_passages(ep.doc.id, until=None if chunk else lo | 1)
        text = "".join(t for *_, t in rows)
        span = _locate_chunk(rows, chunk) if chunk else None
        if span is not None:
            start, end = span
        if span is None:
            # G259: a save's record opens with its filing lines (``# title``, ``**Source:**``, ``**URL:**`` …): the row
            # shows what follows them, never them.
            head = _record_head_end(text)
            src = text[head: head + SNIPPET_CHARS * 2]
        else:
            src = text[start:end]
    if start is not None:
        # R-LS7: a folder file's declared authorship wins over markers, as in
        # `evidence.kind_for` (every row here is an episode, whatever its stem).
        override = meta.get("evidence_kind")
        gaps = tuple(tuple(g) for g in (meta.get("gaps") or []) if isinstance(g, list) and len(g) == 2)
        kind = evidence.speaker_kind(text, start, gaps, saved=override == evidence.SAVE_KIND)
        if kind == evidence.GAP_KIND or evidence.touches_gap(start, end, gaps):
            # Gate B2: Cicada's dropped-middle line is nobody's words — no span,
            # no kind, no hash (the index blanks it; this holds for any row that
            # still carries it).
            start = end = kind = None
        elif evidence.in_label(text, start):
            kind = "page"   # a filing label (a folder, a list) is never anyone's words, as in `evidence.kind_for`
        elif override in evidence.OVERRIDE_KINDS:
            kind = override
        elif override == evidence.AGENT_KIND:
            kind = evidence.agent_words(kind)   # ruling 50: an agent's saved note is never the person's words
        elif meta.get("typed_by_agent"):        # turns another agent typed (`who_typed`)
            kind = evidence.kind_for(ep.doc.ref, text, start, evidence.AgentTurns.of(meta["typed_by_agent"]), gaps)
    snippet, offsets = snippet_window(src, words)
    return SearchHit(
        id=ep.doc.ref,
        name=meta.get("title") or "Untitled",
        type="episode",
        status="active",
        confidence=0.0,
        score=score,
        snippet=snippet,
        kind="episode",
        snippet_offsets=offsets,
        matched_field=ep.label,
        episode_id=ep.doc.ref,
        conversation_id=meta.get("conversation_id") or None,
        harness=meta.get("harness") or None,
        origin=meta.get("origin") or None,
        site=meta.get("site") or None,
        timestamp=meta.get("timestamp") or None,
        start=start,
        end=end,
        # A span without its hash could not be verified (G118 R2); a hit
        # with no span carries neither.
        hash=(meta.get("hash") or None) if start is not None else None,
        evidence_kind=kind,
    )


_RECORD_LINE = re.compile(r"(?:#\s.*|\*\*(?:Source|URL|Site|Channel|Folder|Saved|Author|Posted|Type):\*\*.*|\s*)$")


def _record_head_end(text: str) -> int:
    """Where a save's filing lines end: the offset of its first line that is none of them (0 for a conversation)."""
    at = 0
    for line in text.splitlines(keepends=True):
        if not _RECORD_LINE.match(line.rstrip("\n")):
            return at
        at += len(line)
    return at   # nothing but filing lines: the row shows its title alone


def _episodes_kind(ctx: _Ctx, lexical: list[_Episode]) -> list[SearchHit]:
    chunks: dict[str, str] = {}
    vec: list[str] = []
    for row in (ctx.legs or {}).get("episodes", []):
        stem = _stem(row)
        if stem:
            vec.append(stem)
            chunks.setdefault(stem, row.get("text") or "")
    keys = [ep.doc.ref for ep in lexical]
    if ctx.legs is not None:
        order, scores = _fuse(keys, _dedupe(vec))
    else:
        order, scores = keys, {ref: float(len(keys) - i) for i, ref in enumerate(keys)}
    eps = {ep.doc.ref: ep for ep in lexical}
    missing = [ref for ref in order[: ctx.per_kind] if ref not in eps]
    for ref, doc in ctx.reader.docs_by_ref(("episode",), missing).items():
        eps[ref] = _Episode(doc, "semantic")
    return [
        _episode_hit(ctx, eps[ref], scores.get(ref, 0.0), chunks.get(ref, "") if eps[ref].label == "semantic" else "")
        for ref in order[: ctx.per_kind]
        if ref in eps
    ]


# --- inbox ------------------------------------------------------------------------------


def _inbox_kind(ctx: _Ctx) -> tuple[list[SearchHit], int | None]:
    """Inbox questions, filtered exactly as ``GET /inbox`` filters them:
    a deferred item or one whose subject is gone is not served (G98)."""
    rows = ctx.reader.ranked("inb", ctx.match, INBOX_SCAN)
    docs = ctx.reader.docs([d for d, _ in rows])
    today = str(date.today())
    gone: dict[tuple[str, str], bool] = {}
    ranked: list[tuple[tuple, SearchHit]] = []
    for doc_id, bm in rows:
        doc = docs.get(doc_id)
        if doc is None:
            continue
        meta = doc.meta
        if inbox_questions.is_deferred({"remind_after": meta.get("remind_after")}, today):
            continue
        subject = (meta.get("entity_id") or "", meta.get("kind") or "")
        if subject not in gone:
            # A private helper, on purpose: the SAME test load_inbox applies,
            # so the palette can never offer a card /inbox hides (precedent:
            # sources.py reads link_enrichment's private extractor this way).
            gone[subject] = (inbox_service._subject_gone(ctx.memory_path, *subject)
                             or inbox_service._subject_quiet(ctx.memory_path, subject[0]))
        if gone[subject]:
            continue
        fields = [(meta.get("question", ""), 1.0, "name"), (meta.get("entity_name", ""), 0.9, "alias"),
                  (meta.get("kind", ""), 0.7, "keyword")]
        score, label = quick_score(ctx.tokens, fields)
        snippet, offsets = snippet_window(meta.get("question", ""), ctx.tokens)
        hit = SearchHit(
            id=doc.ref, name=meta.get("question") or doc.ref, type=meta.get("kind") or "inbox",
            status=meta.get("status") or "pending", confidence=0.0, score=score, snippet=snippet,
            kind="inbox", subtitle=meta.get("entity_name") or None, snippet_offsets=offsets,
            matched_field=label, subject_id=meta.get("entity_id") or None,
        )
        # Text match decides, then bm25. The stored priority no longer orders anything (ruling 70): a palette result's
        # place is how well it matches, and the served order of the inbox is `orderIndex` in the app.
        ranked.append(((-score, bm), hit))
    ranked.sort(key=lambda r: r[0])
    total = len(ranked) if len(rows) < INBOX_SCAN else None
    return [hit for _k, hit in ranked][: ctx.per_kind], total


# --- backlog ----------------------------------------------------------------------------


def _backlog_kind(ctx: _Ctx) -> tuple[list[SearchHit], int | None]:
    """G150 (R-B25): backlog items, ranked like the inbox — QuickMatch tiers
    over title, id and keywords, then bm25 — with a dropped item after every
    live one. The palette groups them as "Backlog" and opens the item."""
    rows = ctx.reader.ranked("blg", ctx.match, BACKLOG_SCAN)
    seen = {d for d, _ in rows}
    # G288: an item found only past its own row (a long description's end, a late note) comes after the ones it ties with.
    rows += [(d, float(i)) for i, (d, _piece, _bm) in enumerate(ctx.reader.tails(ctx.match, ctx.tokens, ("backlog",), BACKLOG_SCAN))
             if d not in seen]
    docs = ctx.reader.docs([d for d, _ in rows])
    ranked: list[tuple[tuple, SearchHit]] = []
    for doc_id, bm in rows:
        doc = docs.get(doc_id)
        if doc is None:
            continue
        meta = doc.meta
        keywords = " ".join(x for x in (meta.get("project"), meta.get("status"), meta.get("triage")) if x)
        fields = [(meta.get("title", ""), 1.0, "name"), (meta.get("id", ""), 0.9, "alias"), (keywords, 0.7, "keyword")]
        score, label = quick_score(ctx.tokens, fields)
        snippet, offsets = snippet_window(meta.get("title", ""), ctx.tokens)
        hit = SearchHit(
            id=meta.get("id") or doc.ref, name=meta.get("title") or doc.ref, type=meta.get("triage") or "backlog",
            status=meta.get("status") or "open", confidence=0.0, score=score, snippet=snippet, kind="backlog",
            snippet_offsets=offsets, matched_field=label, subject_id=meta.get("project") or None,
            timestamp=meta.get("updated"),
        )
        ranked.append(((meta.get("status") == "dropped", -score, bm), hit))
    ranked.sort(key=lambda r: r[0])
    total = len(ranked) if len(rows) < BACKLOG_SCAN else None
    return [hit for _k, hit in ranked][: ctx.per_kind], total


# --- the two paths ------------------------------------------------------------------------


def _search_indexed(ctx: _Ctx) -> tuple[dict[str, list[SearchHit]], dict[str, int]]:
    out: dict[str, list[SearchHit]] = {}
    totals: dict[str, int] = {}
    tokens = bool(ctx.tokens)
    claims = _lexical_claims(ctx) if tokens and ({"claim", "entity", "media"} & set(ctx.kinds)) else []
    if "entity" in ctx.kinds:
        tables = ["ent"] if ctx.split_media else ["ent", "med"]
        lexical = _lexical_pages(ctx, tables) if tokens else []
        out["entity"] = _pages_kind(ctx, "entity", lexical, claims)
        if tokens:
            totals["entity"] = sum(ctx.reader.count_pages(t, _TABLE_KIND[t], ctx.match, ctx.tokens) for t in tables)
    if "claim" in ctx.kinds:
        order, scores = _claim_order(ctx, claims)
        out["claim"] = _claims_kind(ctx, claims, order, scores)
        if tokens:
            totals["claim"] = ctx.reader.count("clm", ctx.match)
    if "episode" in ctx.kinds:
        out["episode"] = _episodes_kind(ctx, _lexical_episodes(ctx) if tokens else [])
        if tokens:
            totals["episode"] = ctx.reader.count_episodes(ctx.match)
    if "media" in ctx.kinds:
        out["media"] = _pages_kind(ctx, "media", _lexical_pages(ctx, ["med"]) if tokens else [], claims)
        if tokens:
            totals["media"] = ctx.reader.count_pages("med", "media", ctx.match, ctx.tokens)
    if "inbox" in ctx.kinds and tokens:
        out["inbox"], total = _inbox_kind(ctx)
        if total is not None:
            totals["inbox"] = total
    if "backlog" in ctx.kinds and tokens:
        out["backlog"], total = _backlog_kind(ctx)
        if total is not None:
            totals["backlog"] = total
    return out, totals


def _fm_meta(stem: str, fm: dict) -> dict:
    """The index's page meta, rebuilt from frontmatter (the fallback path)."""
    def strs(value):
        return [str(v).strip() for v in value if str(v or "").strip()] if isinstance(value, list) else []

    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    paper = fm.get("paper") if isinstance(fm.get("paper"), dict) else {}
    return {
        "name": str(fm.get("name") or stem.replace("-", " ").title()),
        "type": str(fm.get("type", "concept") or "concept"),
        "status": str(fm.get("status", "active") or "active"),
        # The index's own tolerant reader: a hand-edited `confidence: high`
        # must not turn the fallback into a 500 (G136 R12).
        "confidence": search_index._float(fm.get("confidence")),
        "summary": "",
        "aliases": strs(fm.get("aliases"))[:8],
        "tags": strs(fm.get("tags"))[:8],
        "authors": strs(paper.get("authors"))[:6],
        "site": str(media.get("site") or ""),
        "channel": str(media.get("channel") or ""),
        "origin": str(fm.get("origin") or ""),
        "saved_at": save_dates.page_day(fm) or "",
    }


def _search_fallback(ctx: _Ctx) -> tuple[dict[str, list[SearchHit]], dict[str, int]]:
    """No usable FTS index yet (building / unavailable): entity and media
    pages from ``bank_index``'s frontmatter cache — names, aliases, tags;
    never a body read and never a parse per request (R6 §4.2) — fused with
    the vector entity leg in hybrid. Claims, conversations and inbox need the
    index and come back empty; ``index_state`` says why."""
    out: dict[str, list[SearchHit]] = {k: [] for k in ctx.kinds}
    totals: dict[str, int] = {}
    if not {"entity", "media"} & set(ctx.kinds):
        return out, totals   # conversations only: every page's frontmatter walked for nothing, 25 ms a search at 4,700 pages
    docs: dict[str, search_index.Doc] = {}
    lexical: dict[str, list[_Page]] = {"entity": [], "media": []}
    for f in bank_index.files(ctx.memory_path, "entities"):
        meta = _fm_meta(f.stem, f.frontmatter or {})
        if meta["status"] == "dropped":
            continue
        doc = search_index.Doc(0, "media" if meta["type"] == "media" else "entity", f.stem, meta)
        docs[f.stem] = doc
        fields = _page_fields(meta)
        if ctx.tokens and all(any(w.startswith(t) for text, _w, _l in fields for w in text_fold.words(text)) for t in ctx.tokens):
            lexical["media" if ctx.split_media and doc.kind == "media" else "entity"].append(_page(doc, ctx.tokens))
    for kind in ("entity", "media"):
        if kind not in ctx.kinds:
            continue
        pages = sorted(lexical[kind], key=lambda p: p.sort)
        if ctx.tokens:
            totals[kind] = len(pages)
        order, scores = [p.doc.ref for p in pages], {p.doc.ref: p.score for p in pages}
        by_ref = {p.doc.ref: p for p in pages}
        if ctx.legs is not None:
            vec = [str((r.get("metadata") or {}).get("entity_id") or "") for r in ctx.legs.get("entities", [])]
            vec = [ref for ref in vec if ref in docs and _belongs(docs[ref].kind == "media", kind, ctx.split_media)]
            order, scores = _fuse(order, _dedupe(vec))
            for ref in order:
                if ref not in by_ref and ref in docs:
                    by_ref[ref] = _Page(docs[ref], scores.get(ref, 0.0), "semantic")
        chosen = [by_ref[ref] for ref in order if ref in by_ref][: ctx.per_kind]
        out[kind] = [_page_hit(p, ctx.tokens, scores.get(p.doc.ref, p.score), "", kind) for p in chosen]
    return out, totals


def search(
    memory_path: Path,
    q: str,
    *,
    kinds: Iterable[str] = ("entity",),
    mode: str = "hybrid",
    per_kind: int = 8,
    freshness_ttl_s: float | None = None,
    embed_fn=None,
    vectors: bool = True,
) -> SearchResponse:
    """Search one bank. ``memory_path`` is the caller's ACTIVE bank (the
    router passes ``settings.memory_path``; MCP will pass its own resolved
    path) — this function never resolves a bank (the split-brain rule).
    ``vectors=False`` ranks by words alone (bm25 in hybrid mode): recall's
    excerpt leg fuses its own vector leg (G207)."""
    wanted = set(kinds)
    ctx = _Ctx(
        memory_path=Path(memory_path),
        reader=None,
        q=q or "",
        tokens=text_fold.query_tokens(q),
        kinds=[k for k in _ORDER if k in wanted] or ["entity"],
        per_kind=max(1, min(int(per_kind or 1), MAX_PER_KIND)),
        mode=mode if mode in MODES else "hybrid",
    )
    ctx.terms, ctx.platforms = described_terms(ctx.q)
    semantic = vectors and ctx.mode == "hybrid" and len(ctx.q.strip()) >= text_fold.MIN_TOKEN_CHARS
    if not ctx.tokens and not semantic:
        return SearchResponse(results=[], totals={}, mode=ctx.mode, index_state="ready")
    state = search_index.ensure_fresh(ctx.memory_path, max_age_s=freshness_ttl_s)
    if semantic:
        ctx.legs = _vector_legs(ctx, embed_fn)
    grouped = None
    if state in ("ready", "stale"):
        try:
            with search_index.Reader(ctx.memory_path) as reader:
                ctx.reader = reader
                grouped, totals = _search_indexed(ctx)
        except sqlite3.DatabaseError as exc:
            logger.warning(f"search_service: index read failed ({type(exc).__name__}); serving the fallback")
            search_index.invalidate(ctx.memory_path)
            state = "unavailable"
        finally:
            ctx.reader = None
    if grouped is None:
        grouped, totals = _search_fallback(ctx)
    if "image" in ctx.kinds:
        grouped["image"] = _image_kind(ctx, embed_fn) if semantic else []
    if "file" in ctx.kinds:
        # ROR-117: the words leg runs on every pass (the palette's prefix pass included, no embedding call); the
        # meaning leg only on a hybrid one.
        grouped["file"] = _file_kind(ctx, embed_fn, semantic)
    meaning_ran = ctx.legs is not None or (semantic and (grouped.get("image") or grouped.get("file")))
    ran = ctx.mode if ctx.mode == "prefix" or meaning_ran else "lexical"
    results = [hit for kind in ctx.kinds for hit in grouped.get(kind, [])]
    _qualify(ctx.memory_path, results)
    top = None
    if ctx.mode == "hybrid" and asks_for_saved(ctx.q) and grouped.get("media"):
        best = grouped["media"][0]
        top = {"kind": "media", "id": best.id}
    return SearchResponse(results=results, totals=totals, mode=ran, index_state=state, top=top)


def _qualify(memory_path: Path, results: list[SearchHit]) -> None:
    """G227: a page hit whose title another page shares carries its qualifier and the name to show (`same_name`)."""
    from api.services import same_name

    same = same_name.qualifiers(memory_path)
    if not same:
        return
    for hit in results:
        if hit.kind in ("entity", "media") and (q := same.get(hit.id)):
            hit.qualifier, hit.display_name = q, same_name.display(hit.name, q)


def _image_kind(ctx: _Ctx, embed_fn) -> list[SearchHit]:
    """Pictures by meaning (vision item 3): the one index's ``images`` kind, only those well above the query's mean
    over every picture (``image_index.LIFT_MIN``) — so a query about nothing pictured returns no group, not its
    nearest picture. Hybrid only: it embeds the query's words (never the image encoder); prefix never reaches it.
    Ranked, not counted (no total)."""
    from api.services import image_index

    hits = []
    for row in image_index.search(ctx.memory_path, ctx.q, top_k=ctx.per_kind, embed_fn=embed_fn):
        meta = row.get("metadata") or {}
        hits.append(SearchHit(
            id=row["key"], name=str(meta.get("title") or "A picture"), type="image", status="active", confidence=0.0,
            score=float(row["score"]), kind="image", matched_field="semantic",
            subject_id=meta.get("entity_id") or None, episode_id=meta.get("episode_id") or None,
            timestamp=meta.get("day") or None, thumbnail=meta.get("thumb") or None,
            image_source=meta.get("source") or None, file_id=meta.get("file_id") or None, at_seconds=meta.get("at"),
        ))
    return hits


def _file_kind(ctx: _Ctx, embed_fn, semantic: bool = True) -> list[SearchHit]:
    """Recordings and videos the person added, and the text read from their pictures (meaning index 2; ROR-117):
    passages found by their words (``file_words``, every pass) and by meaning (hybrid, only those well above the
    query's mean, ``media_files.TEXT_LIFT_MIN``), fused into one hit per passage (``media_files.find``). The snippet
    is the recording's words — never the person's (``subtitle`` says so; a picture's says it was read from the
    picture). Ranked, never counted."""
    from api.services import media_files

    hits = []
    for row in media_files.find(ctx.memory_path, ctx.q, top_k=ctx.per_kind, embed_fn=embed_fn, semantic=semantic,
                                plain_words=ctx.mode == "hybrid"):
        meta = row.get("metadata") or {}
        at = row["at"]
        from_picture = meta.get("from") == "picture"
        snippet, offsets = snippet_window(row.get("text") or "", ctx.tokens)
        hits.append(SearchHit(
            id=f"{meta.get('file_id')}@{int(at)}" + (":text" if from_picture else ""),
            name=str(meta.get("name") or "A recording"),
            type=str(meta.get("kind") or "audio"), status="active", confidence=0.0, score=float(row["score"]),
            snippet=snippet, snippet_offsets=offsets, kind="file",
            matched_field="semantic" if row["via"] == "meaning" else "passage",
            subtitle=("text read from the picture" if from_picture else "the recording's words")
            + f", at {media_files.clock(at)}", file_id=meta.get("file_id") or None,
            at_seconds=at, end_seconds=meta.get("end"),
        ))
    return hits


def lexical_entity_hits(memory_path: Path, query: str, top_k: int = 8) -> list[dict]:
    """MCP recall's keyword leg (``mcp_tools._keyword_search_entities``,
    G140 Q-R1): alias-aware and token-level (R3 P1). Pure lexical:
    claim-reached rows are ``claim_subject_hits``' job."""
    resp = search(memory_path, query, kinds=("entity",), mode="prefix", per_kind=min(top_k, MAX_PER_KIND))
    return [{"entity_id": h.id, "source": "keyword", "score": h.score}
            for h in resp.results if h.matched_field != "claim"]


def claim_subject_hits(memory_path: Path, query: str, top_k: int = 8) -> list[dict]:
    """R3 P2's third recall leg: current beliefs and unsuperseded events mapped to
    the page they are about, deduplicated, best first."""
    resp = search(memory_path, query, kinds=("claim",), mode="prefix", per_kind=MAX_PER_KIND)
    subjects = _dedupe(h.subject_id for h in resp.results if _votes_for_subject(h))
    return [{"entity_id": ref, "source": "claim", "score": 0.0} for ref in subjects][:top_k]
