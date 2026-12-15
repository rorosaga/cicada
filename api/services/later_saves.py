"""The bank's half of a save named by its words (G221, ruling 77e; ``site_later`` holds the pointer outside it).

A save made on a page that names no post (LinkedIn's feed) is written into the bank at once, under a placeholder
address on the site's own host, so the night's Sleep reads it like any other save (ruling 80). This module answers
whether such a save is in the bank yet, and gives it its real link the day the site's saved list names the post:
the same episode, page and ``url_index`` row, re-addressed in place, the placeholder kept as an alias of the row so
an answer the app still holds against it finds the save. Never a second save of the same post.

Nothing here fetches a page or calls a model, and nothing commits: every caller is a writer that holds the bank's
write admission and commits the paths it is given.
"""
from __future__ import annotations

from pathlib import Path

from api.services import private_store
from api.services import episode_ids, episode_scrub, episode_staging, markdown_parser, media_ingestor, site_later


def in_bank(memory_path: Path, site: str, key: str) -> bool:
    """Whether the held save under ``key`` is a save in the bank (under its placeholder address, or the link its list
    gave it since)."""
    from api.services import saved_why

    try:
        saved_why.find_episode(Path(memory_path), site_later.later_url(site, key))
    except saved_why.SavedWhyError:
        return False
    return True


def _relink_episode(path: Path, old: str, new: str) -> bool:
    """The save's episode says its real link: ``url`` and the link's hash in the frontmatter, and the body's own URL
    line. Nothing else moves, and it is not queued again: the post's words are the same words."""
    if not path.is_file():
        return False
    with episode_staging.STAGE_LOCK, episode_ids.episode_lock(path.parent):
        parsed = markdown_parser.parse(path)
        fm = dict(parsed.frontmatter)
        if fm.get("url") != old:
            return False
        fm["url"] = new
        fm["content_hash"] = episode_staging.content_hash(media_ingestor.normalize_url(new))
        # A save's episode carries no turn sidecar (that is a captured conversation's), so the key order stands.
        line = episode_scrub.scrub_for(f"**URL:** {new}", "media")[0]
        body = parsed.body.replace(f"**URL:** {old}", line, 1)
        markdown_parser.write(path, fm, body)
        return True


def _relink_page(path: Path, old: str, new: str) -> bool:
    if not path.is_file():
        return False
    parsed = markdown_parser.parse(path)
    media = parsed.frontmatter.get("media")
    if not isinstance(media, dict) or media.get("url") != old:
        return False
    markdown_parser.write(path, {**parsed.frontmatter,
                                 "media": {**media, "url": new, "url_hash": media_ingestor.url_hash(new)}}, parsed.body)
    return True


def give_link(memory_path: Path, idx: dict, address: str, url: str, aliases=()) -> list[str] | None:
    """The site's list named the post saved under the placeholder ``address``: the save is ``url``'s from now on.

    ``idx`` (the caller's loaded ``url_index``, which it saves) gets the row under the link's own hash, the
    placeholder and the link's other spellings as aliases of it; the episode and the page say the link. Returns the
    bank paths that changed (never the index's own), ``None`` when no save is kept under ``address`` (it never
    reached the bank, or already has its link), and ``[]`` when the post is already kept by its link as a save of
    its own (two saves stand; nothing is merged)."""
    memory_path = Path(memory_path)
    old_h = media_ingestor.url_hash(address)
    row = idx.get(old_h)
    if not isinstance(row, dict) or row.get("alias_of"):
        return None
    item = media_ingestor.RawItem(url=url, aliases=list(aliases or ()))
    if media_ingestor.existing_hash(item, idx) is not None:
        return []
    new_h = media_ingestor.url_hash(url)
    idx[new_h] = {**row, "url": url}
    idx[old_h] = {"media_entity_id": row.get("media_entity_id", ""), "url": address, "alias_of": new_h}
    for entry in idx.values():
        if isinstance(entry, dict) and entry.get("alias_of") == old_h:
            entry["alias_of"] = new_h
    media_ingestor.index_aliases(item, idx, new_h)
    paths: list[str] = []
    episode_id, entity_id = str(row.get("episode_id") or ""), str(row.get("media_entity_id") or "")
    if episode_id and "/" not in episode_id and _relink_episode(
            private_store.path(memory_path, episode_id), address, url):
        paths.append(private_store.rel(episode_id))
    if entity_id and "/" not in entity_id and _relink_page(memory_path / "entities" / f"{entity_id}.md", address, url):
        paths.append(f"entities/{entity_id}.md")
    return paths
