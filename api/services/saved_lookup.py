"""What a saved item that Sleep has not read yet keeps findable (ruling 62, owner 2026-11-04: "enough info so that it
can come up in a relevant conversation and an agent can look further into it"; ruling 80, 2026-11-24: Sleep reads every
save, so a line says whether this one is read yet, in the words of ``saved_words``).

A saved item no model has read holds a title, a link, a site, a date and, when one is already on the page, its own
description. This module finds those by words, engine-free, for the three doors an agent reads memory through: recall,
Ask and the hook's implicit note. Each hit is a line an agent can act on: follow the link, ask the person about it.
Rarity decides, as in the hook's topic leg: a word most saved items hold finds nothing, so a message sharing "guide" with
a title brings nothing up, and two rare words carrying most of the message's rare weight do.

A hit is the page's words: a line here is never the person's, and being found changes nothing. No read path wakes a save
(``saved_mentions``). The query is never logged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path

from loguru import logger

from api.services import bank_index, history_index, save_dates, saved_words, search_index, text_fold

LIVE_STATUSES = frozenset({"active", "decaying"})
#: The message's own subject words read, from its end (the question closes a message).
MAX_TERMS = 16
#: Rows counted per word for its rarity: past this the word is common in any bank that has it.
DF_CAP = 1_000
#: A word held by more than this share of the saved items finds nothing…
COMMON_SHARE = 0.03
#: …never fewer than this: in a small bank no word is common.
COMMON_FLOOR = 5
#: The share of the message's rare weight a hit must carry: two incidental words of a long paste are not its subject.
MIN_COVER = 0.4
#: How much of a description the final check reads.
ABOUT_CHARS = 400
#: In an unasked note (two words or more): the share of a title's own subject words the message must say. The body of a
#: feed item can share words with anything; a title shared by half is what the link is about.
TITLE_COVER = 0.5
#: …and the share of the message's rare weight, higher than a lookup's: nobody asked. Measured on a worst case, 3,000
#: titles drawn from the same 70 technical words: two of four rare words in a coding message brought up a link at 0.4.
NOTE_COVER = 0.6
#: How much of a description rides on a line.
LINE_ABOUT_CHARS = 140
CANDIDATES = 60
#: The vector leg: how many pages it reads, and how far below its best a page may be and still be offered. Relative,
#: since every search model has its own scale (measured on the default: unrelated text sits about 0.04 below a real hit).
MEANING_K = 12
MEANING_GAP = 0.03


@dataclass(frozen=True)
class Hit:
    """One saved item a message's words found. ``page`` is its media page, or None for a tab group."""

    id: str
    title: str
    url: str | None
    site: str | None
    day: str | None
    about: str
    page: str | None
    episode: str | None
    read: bool
    #: Where the save stands (``history_index.save_state``): ``waiting``, ``pile``, ``no-words`` or ``read``; what the
    #: line says about it (``saved_words.tag``). ``""`` from a caller that built a hit by hand.
    state: str = ""
    #: The message is about this one, not about something near it: two of its rare words (or all of a one-word title)
    #: cover :data:`NOTE_COVER` of the message's rare weight and :data:`TITLE_COVER` of the title's own subject words.
    #: The unasked note's strictness, measured here for every caller; recall, Ask and the hook let only a strong hit lead.
    strong: bool = False
    #: G259: why the person saved it, in their own words (the reason they gave, a line of theirs holding its link).
    reason: str = ""


def subject_stems(text: str) -> list[str]:
    """The message's subject words, folded the way a title's are compared, from its end, distinct."""
    out: list[str] = []
    for w in reversed(list(text_fold.words(text or ""))):
        if len(w) < 3 or w in text_fold.SUBJECT_STOPWORDS or w.isdigit():
            continue
        s = text_fold.stem(w)
        if s not in out:
            out.append(s)
        if len(out) == MAX_TERMS:
            break
    return out


def _about(body: str) -> str:
    """A saved page's own description, when it holds one: its ``## Description``, never Cicada's one-line summary."""
    from api.services.link_enrichment import _extract_description_section

    return " ".join((_extract_description_section(body or "") or "").split())


def page_hit(memory_path: Path, ref: str) -> Hit | None:
    entry = bank_index.file(memory_path, "entities", f"{ref}.md")
    if entry is None:
        return None
    fm = entry.frontmatter or {}
    if str(fm.get("status") or "active") not in LIVE_STATUSES:
        return None
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    episodes = [str(e).split("#", 1)[0] for e in (fm.get("source_episodes") or []) if str(e).startswith("ep_")]
    held = [e.frontmatter for e in
            (bank_index.file(memory_path, "episodes", f"{i}.md") for i in episodes[:4]) if e is not None]
    unread = [st for fm in held if (st := _unread_state(fm))]
    return Hit(
        id=ref, title=str(fm.get("name") or ref), url=str(media.get("url") or "") or None,
        site=str(media.get("site") or "") or None,
        day=_local_day(save_dates.page_day(fm)),   # none for a list's save: the day the list was read is not it
        about=_about(entry.body()), page=ref, episode=episodes[0] if episodes else None,
        reason=_reason(memory_path, fm),
        # Ruling 80: a save is read once Sleep or an agent read it; waiting for tonight, waiting its turn or holding
        # nothing to read, it is not, whatever its stored kind. A page several saves made is read when all are.
        read=not unread, state=unread[0] if unread else "read")


def _local_day(raw) -> str | None:
    """The person's own day of a stored stamp (a UTC instant read in this machine's zone; a bare day kept)."""
    from api.services import episode_ids

    d = episode_ids.local_day(raw) if raw else None
    return d.isoformat() if d else None


def _reason(memory_path: Path, fm: dict) -> str:
    from api.services import saved_join

    try:
        return saved_join.page_reason(memory_path, fm)
    except Exception:  # noqa: BLE001 — a reason that cannot be read leaves the hit as it was
        return ""


def _unread_state(fm: dict | None) -> str:
    """``waiting`` / ``pile`` / ``no-words`` for a save no model has read, ``record`` for another service's record,
    else ``""`` (read, or no save at all)."""
    st = history_index.save_state(fm)
    return st if st in ("waiting", "pile", "no-words", "kept", "record") else ""


def _episode_hit(memory_path: Path, ref: str) -> Hit | None:
    entry = bank_index.file(memory_path, "episodes", f"{ref}.md")
    if entry is None:
        return None
    fm = entry.frontmatter or {}
    if not history_index.is_pageless_save(fm) or fm.get("source_deleted_at"):
        return None
    return Hit(id=ref, title=str(fm.get("title") or ref), url=str(fm.get("url") or "") or None, site=None,
               day=_local_day(fm.get("timestamp")), about="", page=None, episode=ref,
               read=history_index.save_state(fm) == "read", state=history_index.save_state(fm) or "")


def _weights(conn, stems: list[str], saved_docs: dict[int, str]) -> tuple[dict[str, float], dict[str, set[int]]]:
    """Each word's rarity over the saved items, and the documents holding it (a media page's title, aliases or
    description; a tab group's passages)."""
    bits = search_index.ROW_BITS
    n = max(1, search_index.row_count(conn, "med") + len(saved_docs))
    weights: dict[str, float] = {}
    rows: dict[str, set[int]] = {}
    for s in stems:
        found = {r >> bits for r in search_index.rowids_at_once(
            conn, f"SELECT rowid FROM med WHERE med MATCH ? LIMIT {DF_CAP}", (f'{{title aliases body}} : "{s}"*',))}
        if saved_docs:
            found |= {d for r in search_index.rowids_at_once(
                conn, f"SELECT rowid FROM pas WHERE pas MATCH ? LIMIT {DF_CAP}", (f'"{s}"*',)) if (d := r >> bits) in saved_docs}
        if not found or len(found) >= DF_CAP or len(found) > max(COMMON_FLOOR, COMMON_SHARE * n):
            continue
        weights[s] = math.log((n + 1) / (len(found) + 0.5))
        rows[s] = found
    return weights, rows


def find(memory_path: Path, text: str, *, k: int = 3, min_shared: int = 2,
         exclude: frozenset[str] = frozenset(), episodes: bool = False, reader=None) -> list[Hit]:
    """At most ``k`` saved items the words of ``text`` are about, best first. ``min_shared``: rare words a hit must share
    (recall's lookup takes one, the hook's unasked note two). ``exclude``: ids already shown. ``episodes``: also tab groups,
    which hold no page and whose words are the person's tabs: only for a caller with the source scope. Never raises."""
    try:
        stems = subject_stems(text)
        if len(stems) < min_shared:
            return []
        memory_path = Path(memory_path)
        from api.services import search_service

        keep_rejects = search_service.asks_for_rejects(text)
        if reader is not None:
            return _find(memory_path, reader, stems, k, min_shared, exclude, episodes, keep_rejects)
        if search_index.ensure_fresh(memory_path) not in ("ready", "stale"):
            return []
        with search_index.Reader(memory_path) as own:
            return _find(memory_path, own, stems, k, min_shared, exclude, episodes, keep_rejects)
    except Exception as exc:  # noqa: BLE001 — a leg fewer, never a failed read
        logger.debug(f"saved lookup skipped ({type(exc).__name__})")
        return []


#: The saved tab groups with no page, per index file and generation (ruling 86 (a), 2026-12-01): a ``LIKE`` over every
#: document's metadata took ~150 ms on a fresh connection to the owner-sized index, on every prompt.
_SAVED_DOCS: dict[str, tuple[str | None, dict[int, str]]] = {}


def _saved_no_page(conn) -> dict[int, str]:
    generation = search_index.generation_of(conn)
    try:
        path = str(next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "") or "")
    except Exception:  # noqa: BLE001
        path = ""
    hit = _SAVED_DOCS.get(path)
    if path and generation is not None and hit is not None and hit[0] == generation:
        return dict(hit[1])
    if path and hit is not None and search_index._AS_IS.get():
        # Inside a prompt's note: the last answer, renewed after it (`search_index.warm_reads`), like the unread scan.
        search_index.request_catch_up(Path(path).parent)
        return dict(hit[1])
    docs = {int(doc_id): str(ref) for doc_id, ref, _meta in conn.execute(
        """SELECT id, ref, meta FROM docs WHERE kind = 'episode' AND meta LIKE '%"saved_no_page": true%'""")}
    if path and generation is not None:
        _SAVED_DOCS[path] = (generation, docs)
    return dict(docs)


def _find(memory_path: Path, reader, stems: list[str], k: int, min_shared: int, exclude: frozenset[str],
          episodes: bool, keep_rejects: bool = False) -> list[Hit]:
    conn = reader.conn
    saved_docs: dict[int, str] = _saved_no_page(conn) if episodes else {}
    weights, rows = _weights(conn, stems, saved_docs)
    if len(weights) < min_shared:
        return []
    total = sum(weights.values())
    score: dict[int, float] = {}
    held: dict[int, int] = {}
    for s, found in rows.items():
        for d in found:
            score[d] = score.get(d, 0.0) + weights[s]
            held[d] = held.get(d, 0) + 1
    order = sorted((d for d in score if held[d] >= min_shared and score[d] >= MIN_COVER * total),
                   key=lambda d: (-score[d], -d))[:CANDIDATES]
    docs = reader.docs(order)
    out: list[tuple[Hit, bool]] = []
    for d in order:
        doc = docs.get(d)
        if doc is None or doc.ref in exclude:
            continue
        if doc.kind == "media" and str(doc.meta.get("status") or "active") in LIVE_STATUSES:
            hit = page_hit(memory_path, doc.ref)
        elif d in saved_docs:
            hit = _episode_hit(memory_path, doc.ref)
        else:
            hit = None
        if hit is None or hit.page in exclude or hit.episode in exclude:
            continue
        # The rule again on the words a line shows, never on a prefix alone: "port" is not "portfolio".
        own = text_fold.subject_terms(f"{hit.title} {hit.about[:ABOUT_CHARS]} {hit.reason}")
        shared = [s for s in weights if s in own]
        if hit.page is not None and (len(shared) < min_shared or sum(weights[s] for s in shared) < MIN_COVER * total):
            continue
        if hit.page is not None:
            title = text_fold.subject_terms(hit.title)
            said = title & set(shared)
            strong = bool(title) and ((len(shared) >= 2 or (bool(said) and said == title))
                      and len(said) >= TITLE_COVER * len(title)
                      and sum(weights[s] for s in shared) >= NOTE_COVER * total)
            # G259: the person's own words about it count as its title does: two of them said is what it is about.
            why = text_fold.subject_terms(hit.reason) & set(shared)
            strong = strong or (len(why) >= 2 and sum(weights[s] for s in why) >= NOTE_COVER * total)
            if min_shared > 1 and not strong:
                continue
            hit = replace(hit, strong=strong)
        reject = not keep_rejects and doc.meta.get("stance") == "reject"
        out.append((hit, reject))
        if sum(1 for _h, r in out if not r) == k:
            break
    # 2026-12-05: a save he marked "Not for me" comes after every like, unless his words ask for what he didn't like.
    out.sort(key=lambda pair: pair[1])
    return [hit for hit, _reject in out][:k]


def by_meaning(memory_path: Path, text: str, *, k: int = 2, exclude: frozenset[str] = frozenset()) -> list[Hit]:
    """Saved pages the stored vectors put near ``text``, for a caller that can judge them (Ask's model reads the header
    saying so). Words leg first: this only adds. One query embedding; never loads a model it does not have. Never raises."""
    if k <= 0:
        return []
    try:
        from api.services.vector_index import SqliteVecIndexer

        rows = SqliteVecIndexer(Path(memory_path)).search_entities(text, top_k=MEANING_K)
    except Exception as exc:  # noqa: BLE001 — a leg fewer
        logger.debug(f"saved meaning leg skipped ({type(exc).__name__})")
        return []
    best = max((float(r.get("score") or 0.0) for r in rows), default=0.0)
    media = [r for r in rows if str((r.get("metadata") or {}).get("type") or "") == "media"
             and float(r.get("score") or 0.0) >= best - MEANING_GAP]
    out: list[Hit] = []
    for row in media:
        ref = str((row.get("metadata") or {}).get("entity_id") or "")
        if not ref or ref in exclude:
            continue
        hit = page_hit(Path(memory_path), ref)
        if hit is not None:
            out.append(hit)
        if len(out) == k:
            break
    return out


def shown_url(url: str) -> str:
    """The link as an agent reads it: the page's own address without the tracking a share added (``fbclid``, ``utm_*``,
    ``ref``…; the set the save path strips, ``media_ingestor``). Display only — the stored link is untouched. A
    click id alone is 40 tokens a line (ROR-100); a query that is the page's own (a video id) stays."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    from api.services.media_ingestor import _TRACKING_PARAMS

    try:
        parts = urlsplit(url)
        if not parts.query:
            return url
        kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith(("utm_", "_aem_"))]
        return urlunsplit(parts._replace(query=urlencode(kept)))
    except ValueError:
        return url


def line(hit: Hit) -> str:
    """One hit as an agent reads it: what it is, where it came from, whether Sleep has read it, how to look further."""
    bits = ", ".join(b for b in (hit.site, f"saved {hit.day}" if hit.day else None, saved_words.tag(hit.state) or None) if b)
    head = f"- {hit.title}" + (f" ({bits})" if bits else "")
    if hit.url:
        head += f" {shown_url(hit.url)}"
    head += f": `{hit.page or hit.episode}`"
    if hit.about:
        about = hit.about if len(hit.about) <= LINE_ABOUT_CHARS else hit.about[:LINE_ABOUT_CHARS - 1].rstrip() + "…"
        head += f": {about}"
    if hit.reason:
        head += f" (saved because, in the person's own words: {hit.reason[:LINE_ABOUT_CHARS]})"
    return head


__all__ = ["Hit", "by_meaning", "find", "line", "page_hit", "shown_url", "subject_stems"]
