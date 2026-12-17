"""A saved post as the post it is (G249, owner 2026-11-30: "it should look more like the layout of an actual linkedin
post with the button that takes you to that post. Same with x and other sources").

A save's episode is markdown (``media_ingestor._episode_body``): ``# title``, then ``**Source:**`` / ``**URL:**`` /
``**Site:**`` / ``**Channel:**`` / ``**Folder:**`` / ``**Saved:**`` lines, then ``## Description`` (the post's own words
as the page showed them), ``## Saved because`` / ``## Why it was saved`` (the person's reason) and ``## User note``. The
Reader used to draw that text as it is stored. This module reads it, once, into the parts a post card draws — who posted
it, when, the words, the picture Cicada already holds, the person's reason, the real link — and the app only draws them.

**Read, never written.** Nothing here changes a file, fetches a page or calls a model. The picture is the one the saved
link's page already has a stored source for (``media_preview.preview_path``: an ``og:image``, a provider's still), served
from Cicada's own cache; a post on a walled site (X, LinkedIn, Instagram) has none, and the card says "Open post" instead.

**Who posted it** is only ever a recorded field: the episode's ``**Channel:**`` line (a list read's ``author``) or its
page's ``media.channel``. A post saved from LinkedIn's feed by the notch (G221, ruling 77e) keeps only the words its
block showed, whose first lines may be "<name> likes this", "Suggested", a reposter, then the author, a headline and a
relative time — an order that is not stable (notch_posts, 2026-11-30), so no line of it is ever taken as the author.
Those lines are kept as ``context``, drawn as the block showed them, above the words.

**A placeholder link** (``?cicada-later=``, :mod:`site_later`) is never offered as the post's address: ``placeholder``
is true and ``url`` is None until the saved list is read and gives the save its real link.
"""
from __future__ import annotations

import re
from pathlib import Path

from api.services import bank_index, media_ingestor, media_preview, reading_hosts, saved_why, site_later

#: A header line of the stored body: ``**Key:** value``.
_FIELD = re.compile(r"^\*\*([A-Za-z][A-Za-z ]{0,30}):\*\*\s?(.*)$")
#: A relative time as a feed shows it beside a post: "5m", "3h •", "2d • Edited •", "1w", "3mo", "1yr".
_RELATIVE_TIME = re.compile(r"^\d{1,3}\s?(s|m|h|d|w|mo|yr|y)\b(\s*[•·].*)?$", re.IGNORECASE)
#: Lines a feed puts above a post that say nothing about it.
_FEED_NOISE = frozenset({"feed post", "suggested", "promoted", "sponsored"})
#: A post's own line stored escaped so it never reads as the episode's markup (ruling 88, `mcp_tools._post_text`).
_MARKUP_ESCAPE = re.compile(r"(?m)^\\(?=#|\*\*)")
#: How far down a notch block's header can run before the words start.
_HEADER_LINES = 8
#: The compact form's words, for a queue row.
EXCERPT_MAX = 180

_REASON_HEADINGS = tuple(h.removeprefix("## ").strip().lower() for h in saved_why.REASON_HEADINGS)


def is_placeholder(url: str | None) -> bool:
    """A notch save's stand-in address (``site_later.later_url``), never a post's."""
    return site_later.key_of(url) is not None


def _parse(body: str) -> tuple[dict[str, str], dict[str, str]]:
    """The body's header fields (lower-cased keys) and its ``## `` sections (lower-cased headings → their text)."""
    fields: dict[str, str] = {}
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in (body or "").splitlines():
        if line.startswith("## "):
            current = sections.setdefault(line[3:].strip().lower(), [])
            continue
        if current is not None:
            current.append(line)
            continue
        m = _FIELD.match(line.strip())
        if m:
            fields.setdefault(m.group(1).strip().lower(), m.group(2).strip())
    return fields, {k: "\n".join(v).strip() for k, v in sections.items()}


def _split_feed_header(words: str) -> tuple[list[str], str]:
    """A feed block's header lines (what the feed showed above the post) and the post's own words. Only when a relative
    time closes the header within its first lines; otherwise every line is the post's."""
    lines = words.splitlines()
    for i, line in enumerate(lines[:_HEADER_LINES]):
        if _RELATIVE_TIME.match(line.strip()):
            header = [h.strip() for h in lines[:i] if h.strip() and h.strip().lower() not in _FEED_NOISE]
            return header, "\n".join(lines[i + 1:]).strip()
    head = lines[0].strip().lower() if lines else ""
    if head in _FEED_NOISE:
        return [], "\n".join(lines[1:]).strip()
    return [], words.strip()


def _fold(text: str) -> str:
    return " ".join("".join(c.lower() if c.isalnum() else " " for c in text).split())


def _repeats(title: str, words: str) -> bool:
    """A title that is the post's own words (its first line, or any run of them cut short) is not said twice."""
    head = _fold(title.rstrip(".… "))
    return bool(head) and head in _fold(words)


def _page(memory_path: Path, entity_id: str | None) -> dict:
    if not entity_id:
        return {}
    f = bank_index.file(memory_path, "entities", f"{entity_id}.md")
    return dict(f.frontmatter or {}) if f is not None else {}


def _read_words(memory_path: Path, entity_id: str | None, page: dict) -> str:
    """G259: what an agent's read of a word-less save found (the page's ``## Description``), for a card whose save
    holds no words of its own. Only a page a read stamped: a description from anywhere else is not this post's."""
    if not entity_id or not isinstance(page.get("read"), dict):
        return ""
    from api.services import link_enrichment

    f = bank_index.file(memory_path, "entities", f"{entity_id}.md")
    return (link_enrichment._extract_description_section(f.body() or "") or "").strip() if f is not None else ""


def _author(platform: str | None, fields: dict[str, str], page: dict) -> str | None:
    media = page.get("media") if isinstance(page.get("media"), dict) else {}
    author = (fields.get("channel") or str(media.get("channel") or "")).strip() or None
    if author and platform == "x" and " " not in author and not author.startswith("@"):
        author = "@" + author
    return author


def _picture(memory_path: Path, episode_id: str, fm: dict, sections: dict[str, str], with_reason: bool) -> dict:
    """A picture saved from the phone (``saved_images``) as a card: the picture, the person's reason, the text read
    from it. ``platform`` is ``picture``; it has no link."""
    from api.services import picture_check, saved_images

    reason = reason_at = None
    if with_reason:
        got = saved_why.reason_of(memory_path, [episode_id])
        if got is not None and got.text:
            reason, reason_at = got.text, (got.at or None)
    shown = saved_images.stored_preview(memory_path, fm) or saved_images.stored_original(memory_path, fm)
    return {
        "platform": "picture", "url": None, "placeholder": False, "author": None, "context": [],
        "posted": None, "title": None,
        "text": sections.get(saved_images.TEXT_HEADING.removeprefix("## ").lower(), ""),
        "reason": reason, "reason_at": reason_at, "reason_inherited": False,
        "note": sections.get("user note") or None, "folder": None,
        "saved": str(fm.get("saved_at") or "").strip() or None, "site": None,
        "preview": saved_images.picture_path(episode_id) if shown is not None else None,
        "media_entity_id": None,
        "look": picture_check.look_of(memory_path, episode_id),
    }


def of(memory_path: Path, episode_id: str, fm: dict, body: str, *, with_reason: bool = True) -> dict | None:
    """The post card's parts for a save's episode, or None for anything that is not a saved link or picture."""
    from api.services import saved_images

    fm = fm or {}
    fields, sections = _parse(body)
    if saved_images.is_saved_image(fm):
        return _picture(memory_path, episode_id, fm, sections, with_reason)
    raw_url = str(fm.get("url") or fields.get("url") or "").strip()
    if not raw_url:
        return None
    placeholder = is_placeholder(raw_url)
    platform = reading_hosts.mark_key(raw_url)
    entity_id = str(fm.get("media_entity_id") or "").strip() or None
    page = _page(memory_path, entity_id)

    # Ruling 88: a post's line that would read as markup was stored escaped; the card shows it as the post wrote it.
    words = _MARKUP_ESCAPE.sub("", sections.get("description", ""))
    context, words = _split_feed_header(words) if platform == "linkedin" else ([], words.strip())
    text_from = "post" if words else None
    if not words and (read := _read_words(memory_path, entity_id, page)):
        words, text_from = read, "read"
    media = page.get("media") if isinstance(page.get("media"), dict) else {}
    reason = reason_at = None
    inherited = False
    if with_reason:
        got = saved_why.reason_of(memory_path, [episode_id])
        if got is not None and got.text:
            reason, reason_at, inherited = got.text, (got.at or None), bool(got.inherited_from)
    if reason is None:
        for heading in _REASON_HEADINGS:
            if sections.get(heading):
                reason = sections[heading]
                break
    preview = media_preview.preview_path(entity_id, page) if entity_id and page else None
    title = str(fm.get("title") or "").strip()
    if (not title or media_ingestor.is_placeholder_title(raw_url, title)) and str(page.get("name") or "").strip():
        # G259: the save keeps the address's stand-in ("Instagram post"); a read gave its page the real title.
        title = str(page["name"]).strip()
    return {
        "platform": platform,
        "url": None if placeholder else raw_url,
        "placeholder": placeholder,
        "author": _author(platform, fields, page),
        "context": context,
        "posted": str(fm.get("posted") or media.get("posted") or "").strip() or None,
        "title": title if title and not _repeats(title, words) else None,
        "text": words,
        # "read": the words are an agent's read of the post, not the post as the save kept it.
        "text_from": text_from,
        "reason": reason,
        "reason_at": reason_at,
        "reason_inherited": inherited,
        "note": sections.get("user note") or None,
        "folder": str(fm.get("folder") or fields.get("folder") or "").strip() or None,
        "saved": fields.get("saved") or None,
        "site": fields.get("site") or None,
        "preview": preview,
        "media_entity_id": entity_id,
    }


def brief(memory_path: Path, episode_id: str, fm: dict, body: str) -> dict | None:
    """The compact form for a queue row: who, a few words, the picture, and whether the link is real yet. No reason
    lookup (a row draws none), so a list of thousands reads no other file but each save's page header."""
    post = of(memory_path, episode_id, fm, body, with_reason=False)
    if post is None:
        return None
    words = " ".join(post["text"].split())
    excerpt = words if len(words) <= EXCERPT_MAX else words[:EXCERPT_MAX].rsplit(" ", 1)[0] + "…"
    return {"author": post["author"], "excerpt": excerpt or None, "preview": post["preview"],
            "placeholder": post["placeholder"]}
