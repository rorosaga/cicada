"""G245 (owner 2026-12-21: thousands of saved cards all titled "Instagram post"): a save kept with a title and a link only
gains the post's words the day its list shows them.

A list read used to keep a post as its link alone where the page draws no words (a grid of pictures). A later read that
does carry the words fills them in, once, on the save already held: never a second save, never over words a save has
(ruling 88: a list read rewrites no stored words). The words are the post author's, written as a description, never the
person's.

A save is always read (ruling 80), so one that had nothing to read now has: it waits its turn in the pile when the read
brought many, or for tonight when it brought a few. A save a model has already read is left as it is: its evidence points
into that text. The new section goes at the end of the episode, so every byte already there stays where it was.

No model and no request here; the caller holds the write admission and commits the paths.
"""
from __future__ import annotations

from pathlib import Path

from api.services import (episode_ids, episode_scrub, evidence, history_index, link_enrichment, markdown_parser, media_ingestor,
                          private_store)

HEADING = "## Description"
#: Where a save may stand and still be given words: not read by a model yet, still on its list.
FILLABLE = ("pile", "waiting", "no-words", "kept")


def is_bare_title(url: str, title, author: str | None = None) -> bool:
    """Does ``title`` say nothing but what the link or the account gave ("Instagram post", "Post by <account>")?"""
    return media_ingestor.is_placeholder_title(url, title) or bool(author) and str(title or "") == f"Post by {author}"


def _fill_episode(path: Path, *, text: str, title: str | None, url: str, author: str | None, bulk: bool, bank: str,
                  keep: bool = False) -> bool:
    if not path.is_file():
        return False
    with episode_ids.episode_lock(path.parent):
        parsed = markdown_parser.parse(path)
        fm, body = dict(parsed.frontmatter), parsed.body
        state = history_index.save_state(fm)
        if state not in FILLABLE or fm.get("source_deleted_at"):   # read already, off its list, or removed by the person
            return False
        changed = False
        if title and is_bare_title(url, fm.get("title"), author) and fm.get("title") != title:
            fm["title"], changed = title, True
        if text and HEADING not in body.splitlines():
            words = episode_scrub.scrub_body(evidence.quote_markers(text), writer="media", bank=bank)
            body, changed = f"{body.rstrip(chr(10))}\n\n{HEADING}\n{words}\n", True
            if state == "no-words":      # it holds something to read now
                fm.pop("processed_by", None)
                fm["processed"] = bulk or keep
                if bulk or keep:
                    fm["processed_by"] = history_index.KEPT_BY if keep else history_index.INDEXED_BY
        if changed:
            markdown_parser.write(path, fm, body)
        return changed


def _fill_page(path: Path, *, text: str, title: str | None, url: str, author: str | None) -> bool:
    if not path.is_file():
        return False
    parsed = markdown_parser.parse(path)
    fm, body, changed = dict(parsed.frontmatter), parsed.body, False
    if fm.get("type") != "media" or fm.get("status") in ("archived", "dropped"):
        return False
    if title and is_bare_title(url, fm.get("name"), author) and fm.get("name") != title:
        fm["name"], changed = title, True
    if text and not link_enrichment._extract_description_section(body).strip():
        body, changed = link_enrichment._upsert_description(body, text), True
    if changed:
        markdown_parser.write(path, fm, body)
    return changed


def give(memory_path: Path, entry: dict, *, url: str, title: str | None, text: str, author: str | None,
         bulk: bool, keep: bool = False) -> list[str]:
    """Give the save ``entry`` (its url-index row, changed here; the caller saves the index) the words and the title its
    list shows now. ``keep``: one that had nothing to read is kept with its words, never queued (``history_index.KEPT_BY``).
    Returns the memory-relative paths that changed, empty when it had them. The page keeps its id."""
    memory_path = Path(memory_path)
    paths: list[str] = []
    episode_id, page_id = str(entry.get("episode_id") or ""), str(entry.get("media_entity_id") or "")
    if episode_id and "/" not in episode_id and _fill_episode(
            private_store.path(memory_path, episode_id), text=text, title=title, url=url, author=author, bulk=bulk,
            bank=memory_path.name, keep=keep):
        paths.append(private_store.rel(episode_id))
    if page_id and "/" not in page_id and _fill_page(
            memory_path / "entities" / f"{page_id}.md", text=text, title=title, url=url, author=author):
        paths.append(f"entities/{page_id}.md")
    if title and is_bare_title(url, entry.get("title"), author):
        entry["title"] = title
    return paths
