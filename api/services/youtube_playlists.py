"""The playlists a saved video sits in, as YouTube has them now (G245, owner 2026-12-21: a site's folders followed as they are).

A video saved from one playlist carries that playlist on its save's ``folder``; every playlist it is in is on its page's
``collections`` (beside lists that are no playlist: Watch later, a browser folder). So a playlist renamed, deleted, or that a
video left, is followed in both places. Only a playlist is ever touched: a name YouTube's own index listed before
(``youtube_lists``' hashes), or one a Takeout or a read saved a video under. The save itself always stays."""
from __future__ import annotations

from pathlib import Path

from api.services import bank_index, episode_staging, folder_pass, id_utils, markdown_parser, private_store, save_folders

ORIGIN = "youtube-playlist"
#: YouTube's own lists, never a playlist that can be gone from the index (Takeout's names for them too).
FIXED = frozenset({"watch later", "liked videos", "favorites", "history"})


def _own(fm: dict) -> str | None:
    name = str(fm.get("folder") or "").strip()
    return name if str(fm.get("origin") or "") == ORIGIN and name and name.casefold() not in FIXED else None


def held_in(memory_path: Path, listed_before=()) -> dict[str, list[str]]:
    """``{playlist: [page id, ...]}``. ``listed_before``: hashes of the names the index listed the last time. A video the
    person removed from Cicada is in none."""
    memory_path = Path(memory_path)
    names: dict[str, str] = {}
    removed: set[str] = set()
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter or {}
        if fm.get("source_deleted_at") and fm.get("media_entity_id"):
            removed.add(str(fm["media_entity_id"]))
        elif (own := _own(fm)) is not None:
            names.setdefault(own.casefold(), own)
    known, out = set(listed_before or ()), {}
    for entry in bank_index.files(memory_path, "entities"):
        fm = entry.frontmatter or {}
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        if fm.get("type") != "media" or entry.stem in removed or "youtu" not in str(media.get("url") or fm.get("url") or ""):
            continue
        for name in id_utils.page_lists(fm):
            low = name.casefold()
            if low in FIXED or (low not in names and folder_pass.folder_hash(name) not in known):
                continue
            out.setdefault(names.setdefault(low, name), []).append(entry.stem)
    return out


def refile(memory_path: Path, page_ids, change: dict[str, str | None]) -> list[str]:
    """On each page and on its saves, every playlist of ``change`` takes its new name, or goes (``None``). All at once, so two
    that swapped names do not merge. Returns the memory-relative files that changed. The caller holds the pages."""
    memory_path = Path(memory_path)
    change = {old.casefold(): new for old, new in change.items()}
    wanted, paths = set(page_ids), []

    def new_lists(lists: list[str]) -> list[str]:
        return save_folders.unique([change.get(n.casefold(), n) for n in lists])

    for page in sorted(wanted):
        path = memory_path / "entities" / f"{page}.md"
        if not path.is_file():
            continue
        parsed = markdown_parser.parse(path)
        lists = id_utils.page_lists(parsed.frontmatter)
        after = new_lists(lists)
        if after == lists:
            continue
        fm = dict(parsed.frontmatter)
        for key, value in (("collections", after), ("folder", after[0] if after else None)):
            if value:
                fm[key] = value
            else:
                fm.pop(key, None)
        markdown_parser.write(path, fm, parsed.body)
        paths.append(f"entities/{page}.md")

    def edit(fm: dict) -> bool:
        own = _own(fm)
        if own is None or own.casefold() not in change:
            return False
        if new := change[own.casefold()]:
            fm["folder"] = new
        else:
            fm.pop("folder")
        return True

    for f in list(bank_index.files(memory_path, "episodes")):
        fm = f.frontmatter or {}
        own = _own(fm)
        if own and own.casefold() in change and str(fm.get("media_entity_id") or "") in wanted \
                and episode_staging.amend_frontmatter(f.path, edit):
            paths.append(private_store.rel(f.path.stem))
    return paths
