"""Look-alikes (G260 S3, owner 2026-12-05): the saves that look like one save, from every source.

One body for both doors: the app's entity card reads it through ``GET /sources/saved/{id}/like`` and an agent through
``cicada_find_saved(like=<id>)``. The neighbours come from :func:`image_index.neighbours` (the save's picture against
every other save's picture, else its words against every other save's words, lift-scored); this module only names
them as the card and the tool show them: a title, the link and its site, the picture's API path, the score.

Derived, local and quiet: nothing is embedded, fetched or written, the vectors never leave the Mac, and the id asked
about is never logged. A save that is gone, dropped or not a save is :class:`NotASave` (the route's 404, the tool's
refusal).

Where "same ingredient" plugs in later: a look (``design_refs``) carries technique keys, and the looks that share one
are a second row beside these (``design_refs`` lists a technique's evidence); it is a second list in this body, never
a second route.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from api.services import image_index, media_preview

K_DEFAULT = 8


class NotASave(LookupError):
    """The id names no live saved page in this bank."""


def site_of(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _picture(memory_path: Path, entity_id: str, fm: dict, thumb: str | None) -> str | None:
    """The picture the index compared (its API path), else the one the saves grid shows (``served_path``)."""
    return thumb or media_preview.served_path(memory_path, entity_id, fm)


def _named(memory_path: Path, hit: dict) -> dict | None:
    eid = hit["entity_id"]
    fm = image_index.save_page(memory_path, eid)
    if fm is None:
        return None
    url = image_index.url_of(fm)
    return {"id": eid, "title": str(fm.get("name") or eid), "url": url or None, "site": site_of(url) or None,
            "picture": _picture(memory_path, eid, fm, hit.get("thumb")), "score": hit["score"]}


def search(memory_path, query: str | None = None, image: bytes | None = None, k: int = K_DEFAULT, *,
           embed_fn=None, embedder="default") -> dict:
    """G260 S8 — find saves from every source by words or by a picture. One body for both doors (the app's Saved find
    through ``POST /saved/find``, an agent through ``cicada_find_saved(query=… | image_…=…)``).

    ``{"by": "words" | "picture", "items": [{"id", "title", "url", "site", "picture", "score", "via"}], "unavailable"?}``,
    best first, at most ``k``. ``via`` says what matched: ``picture`` (what it looks like), ``words`` (what it says).
    With a picture it is looked up by that picture alone; the query text and the picture's bytes are never kept or
    logged, and nothing here fetches a model (``unavailable: "picture_model"`` says the encoder is not on this Mac)."""
    memory_path = Path(memory_path)
    k = max(1, min(int(k or K_DEFAULT), image_index.NEIGHBOURS_MAX))
    if image is not None:
        got = image_index.search_saves_by_picture(memory_path, image, k, embedder=embedder)
        by = "picture"
    else:
        got = image_index.search_saves(memory_path, query or "", k, embed_fn=embed_fn)
        by = "words"
    items = []
    for hit in got["items"]:
        item = _named(memory_path, hit)
        if item is not None:
            item["via"] = hit.get("via", [])
            items.append(item)
    out = {"by": by, "items": items}
    if got.get("unavailable"):
        out["unavailable"] = got["unavailable"]
    return out


def find(memory_path, entity_id: str, k: int = K_DEFAULT) -> dict:
    """``{"of", "basis" ("picture" | "words" | None), "items": [{"id", "title", "url", "site", "picture", "score"}]}``,
    best first, at most ``k`` (1 to ``image_index.NEIGHBOURS_MAX``). ``basis`` None: the save has neither a picture
    nor words of its own in the index yet, so nothing can be alike."""
    memory_path = Path(memory_path)
    entity_id = str(entity_id or "").strip()
    if not entity_id or "/" in entity_id or entity_id.startswith(".") or image_index.save_page(memory_path, entity_id) is None:
        raise NotASave(entity_id)
    got = image_index.neighbours(memory_path, entity_id, k)
    items = [item for hit in got["items"] if (item := _named(memory_path, hit)) is not None]
    return {"of": entity_id, "basis": got["basis"], "items": items}

