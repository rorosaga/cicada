"""G260 S2 (owner 2026-12-05: "SAVED becomes an extension of SOURCES") — every save, from every source, in one list.

`GET /saved/items` reads this: what the person saved on purpose (the Sources overview's ``saved`` rows), filtered by one
:class:`SavedFilter` — the source, one of its streams, one of its folders, the order and the find — that Graph › Grid
and Sources › Saved share, so a filter set on one travels to the others unchanged.

**One set, never a second.** A source's saves are exactly the rows its own page lists
(``channel_items.filtered_rows`` on the source's channel), so a source page's "All N" and this grid filtered to that
source hold the same set and the same count. "All saves" is their union, each save once, under the first source that
lists it (in the catalogue's order).

Read-only, engine-free, nothing fetched: titles, days, the site and the person's own reason, as the items route serves
them; never a body. Not a Store domain: the app keeps each answer in memory and revalidates it with the route's ETag.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from api.services import (channel_items, id_utils, media_preview, save_accounts, save_dates, saved_groups, source_overview, source_streams,
                          text_fold)

#: Folded into the route's ETag; bump it when the body changes for the same bank files.
#: v4 (G245, 2026-12-21): the `authors` facet and the `author` filter.
#: v3 (G245, 2026-12-21): `latest` is the newest day something was saved, or null; saves nobody can date go last.
#: v6 (G291): the `accounts` facet, the `account` filter and a row's `savedFrom`.
SHAPE = "saved-items-6"   # v2: `group` on rows, the `groups` facet and the group filter (G260 S5)
#: How the grid is ordered. "look" (G260 S4): the saves with a picture by ``image_index.look_order`` (like next to
#: like), then the rest newest first.
ORDERS = ("newest", "oldest", "look")
LIMIT_DEFAULT = 60
LIMIT_MAX = channel_items.LIMIT_MAX
#: The most folder chips one source offers; the rest are reached through the find.
FOLDERS_MAX = 200
#: The pictures on a folder's card, and how many of its newest saves are looked at for them.
COVERS = 4
COVERS_LOOKED = 60
#: The most accounts one source offers, the ones with most saves first; the rest are reached through the find.
AUTHORS_MAX = 60


class UnknownFilter(ValueError):
    """The filter names a source or stream this bank cannot list: the route answers 404, never an empty grid."""


@dataclass(frozen=True)
class SavedFilter:
    """What the saves grid shows. Every field is optional: none is every save, newest first."""
    source: str | None = None
    stream: str | None = None
    folder: str | None = None
    order: str = "newest"
    q: str | None = None
    #: G260 S5: one of his groups (`saved_groups`), ``other``, or ``none`` (the saves not in a group yet).
    group: str | None = None
    #: G245: the account that posted it, by name (its case and a leading @ aside); within one source.
    author: str | None = None
    #: G291: the person's own account it was saved from, by its name there; within one source.
    account: str | None = None

    def key(self) -> str:
        """One stable line for the ETag (the find rides it, never a log)."""
        return "|".join(str(v or "") for v in (self.source, self.stream, self.folder, self.order, self.q, self.group,
                                               self.author, self.account))


def _saved_specs() -> list[source_overview.SourceSpec]:
    return [spec for spec in source_overview.CATALOG if spec.id in source_overview.SAVED_SOURCES]


def _channel(spec: source_overview.SourceSpec) -> str:
    return spec.channel or spec.id


def _sources(memory_path: Path) -> list[tuple[source_overview.SourceSpec, list[dict]]]:
    """Every saved source this bank can list, with its rows (unfiltered, unsorted; never mutated here)."""
    out = []
    for spec in _saved_specs():
        channel = _channel(spec)
        if channel_items.known(memory_path, channel):
            out.append((spec, channel_items.filtered_rows(memory_path, channel)))
    return out


def _streams_of(spec: source_overview.SourceSpec, *, members_only: bool = True) -> list[source_streams.Spec]:
    """The source's streams; by default only those that are lists of pages (``counts == "members"``), the ones a stream
    chip can narrow to. Any of its streams is a valid filter (a source page's "All N" may name one that is the whole
    channel, which keeps every row)."""
    channel = _channel(spec)
    return [s for group in source_streams.groups() for s in group.specs
            if (s.source == spec.id or s.channel == channel) and (s.counts == "members" or not members_only)]


def _stream_facets(memory_path: Path, spec, rows: list[dict]) -> list[dict]:
    have = {r.get("id") for r in rows}
    out = []
    for stream in _streams_of(spec):
        held = source_streams.stream_members(memory_path, stream.id) or frozenset()
        # A stream on the source's own channel also lists what another door kept first (`filtered_rows`).
        count = len(held) if stream.channel == _channel(spec) else len(held & have)
        if count:
            out.append({"id": stream.id, "label": stream.label, "count": count})
    return out


def _folder_names(row: dict, pages: dict[str, dict], eps) -> list[str]:
    names = list(eps.folders_of.get(str(row.get("_episode") or ""), ()))
    names += list(id_utils.page_lists(pages.get(row.get("id"), {})))
    return names


def _folder_facets(memory_path: Path, spec, rows: list[dict]) -> list[dict]:
    """The site's own folders among ``rows`` (a bookmark folder, a collection, a playlist), by how many saves each holds;
    a list that is one of the source's streams is a stream chip, never a folder."""
    streams = {text_fold.fold(n).strip().casefold() for s in _streams_of(spec) for n in (s.label, s.list_label) if n}
    pages = channel_items.media_pages(memory_path)
    eps = source_streams.episodes(memory_path)
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    newest: dict[str, list[tuple[float, str]]] = {}
    for row in rows:
        seen = set()
        for name in _folder_names(row, pages, eps):
            key = text_fold.fold(str(name)).strip().casefold()
            if not key or key in streams or key in seen:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
            shown.setdefault(key, str(name).strip())
            newest.setdefault(key, []).append((-float(row.get("_sort") or 0), row["id"]))
    ordered = sorted(counts, key=lambda k: (-counts[k], shown[k].casefold()))
    return [{"name": shown[k], "count": counts[k], "covers": _covers(memory_path, newest[k], pages)}
            for k in ordered[:FOLDERS_MAX]]


def _covers(memory_path: Path, saves: list[tuple[float, str]], pages: dict) -> list[str]:
    """The pictures a folder's card shows: up to :data:`COVERS` of its newest saves that have one stored
    (`GET /entities/{id}/preview` paths, never a site's own address), looking at its newest :data:`COVERS_LOOKED` alone."""
    out: list[str] = []
    for _, save in sorted(saves)[:COVERS_LOOKED]:
        if path := media_preview.served_path(memory_path, save, pages.get(save) or {}):
            out.append(path)
            if len(out) == COVERS:
                break
    return out


def author_key(name) -> str:
    """An account's name as two spellings of it compare: folded, without a leading @."""
    return text_fold.fold(str(name or "")).strip().casefold().lstrip("@")


def _author_facets(rows: list[dict]) -> list[dict]:
    """The accounts ``rows`` were posted by, with how many each: ``[{name, count}]``, most first."""
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    for row in rows:
        if key := author_key(row.get("_author")):
            counts[key] = counts.get(key, 0) + 1
            shown.setdefault(key, str(row["_author"]))
    ordered = sorted(counts, key=lambda k: (-counts[k], k))
    return [{"name": shown[k], "count": counts[k]} for k in ordered[:AUTHORS_MAX]]


def _account_facets(memory_path: Path, spec, rows: list[dict]) -> list[dict]:
    """The person's own accounts on this source, with how many of ``rows`` were saved from each. Empty with one: there is
    nothing to tell apart. A save nothing named an account for is counted under none."""
    site = save_accounts.site_of(spec.id)
    accounts = save_accounts.several(memory_path, site)
    if not accounts:
        return []
    labels = save_accounts.labels(memory_path)
    counts: dict[str, int] = {}
    for row in rows:
        for name in {n.casefold() for n in labels.get(str(row.get("_episode") or ""), {}).get(site, ())}:
            counts[name] = counts.get(name, 0) + 1
    return [{**a, "count": counts.get(a["handle"].casefold(), 0)} for a in accounts]


def _newest(rows: list[dict]) -> str | None:
    """The newest day one of ``rows`` was saved; ``None`` when no day is known. Never the day a list was read."""
    return max((r["day"] for r in rows if r.get("day")), default=None)


def order_stamp(memory_path: Path, order: str, q: str | None = None) -> str:
    """What else an answer rides, for the routes' ETags: the picture space for "look" and for a find (G260 S8: a find
    also matches what the saves look like), nothing for a day order with no find."""
    if order != "look" and not (q and text_fold.fold(q).strip()):
        return ""
    from api.services import image_index

    return image_index.look_order(memory_path)[0]


def _sort(memory_path: Path, rows: list[dict], order: str) -> list[dict]:
    if order == "oldest":   # a save with no date at all is not the oldest one: it goes last either way
        return sorted(rows, key=lambda r: (save_dates.undated(r["_sort"]), r["_sort"], r["title"].casefold(), r["id"]))
    if order == "look":
        from api.services import image_index

        place = image_index.look_order(memory_path)[1]
        last = len(place)
        return sorted(rows, key=lambda r: (place.get(r["id"], last), -r["_sort"], r["title"].casefold(), r["id"]))
    return sorted(rows, key=lambda r: (-r["_sort"], r["title"].casefold(), r["id"]))


def _select(memory_path: Path, flt: SavedFilter) -> dict:
    """What ``flt`` keeps, before the page: the sources' rows, a chosen source's chips, and the kept rows in order.
    Raises :class:`UnknownFilter` for a source, stream or order this bank cannot list. :func:`read` is its reader:
    Sources › Saved and Graph › Grid hold one set under one filter."""
    if flt.order not in ORDERS:
        raise UnknownFilter(flt.order)
    listed = _sources(memory_path)

    sources = []
    newest: dict[str, float] = {}
    union: dict[str, tuple[str, dict]] = {}
    for spec, rows in listed:
        if not rows:
            continue
        sources.append({"id": spec.id, "label": spec.label, "mark": spec.mark, "channel": _channel(spec),
                        "count": len(rows), "latest": _newest(rows)})
        newest[spec.id] = max(r["_sort"] for r in rows)
        for row in rows:
            union.setdefault(row["id"], (spec.id, row))
    sources.sort(key=lambda s: (newest[s["id"]], s["count"]), reverse=True)   # a source with no date goes last

    streams: list[dict] = []
    folders: list[dict] = []
    authors: list[dict] = []
    accounts: list[dict] = []
    if flt.source:
        found = next(((spec, rows) for spec, rows in listed if spec.id == flt.source), None)
        if found is None:
            raise UnknownFilter(flt.source)
        spec, rows = found
        channel = _channel(spec)
        streams = _stream_facets(memory_path, spec, rows)
        if flt.stream:
            if flt.stream not in {s.id for s in _streams_of(spec, members_only=False)}:
                raise UnknownFilter(flt.stream)
            try:
                rows = channel_items.filtered_rows(memory_path, channel, stream=flt.stream)
            except channel_items.UnknownStream:
                raise UnknownFilter(flt.stream) from None
        accounts = _account_facets(memory_path, spec, rows)
        if flt.account:
            site, labels = save_accounts.site_of(spec.id), save_accounts.labels(memory_path)
            rows = [row for row in rows if any(save_accounts.same(n, flt.account) for n in
                                               labels.get(str(row.get("_episode") or ""), {}).get(site, ()))]
        folders = _folder_facets(memory_path, spec, rows)
        if flt.folder and text_fold.fold(flt.folder).strip():
            filed = {r["id"] for r in channel_items.filtered_rows(memory_path, channel, stream=flt.stream, folder=flt.folder)}
            rows = [row for row in rows if row["id"] in filed]
        authors = _author_facets(rows)
        if wanted := author_key(flt.author):
            rows = [row for row in rows if author_key(row.get("_author")) == wanted]
        tagged = [(spec.id, row) for row in rows]
    else:
        if flt.stream:
            raise UnknownFilter(flt.stream)   # a stream is always one source's
        if flt.account:
            raise UnknownFilter(flt.account)
        if flt.author:
            raise UnknownFilter(flt.author)   # so is an account: one name on two sites is two accounts
        tagged = list(union.values())

    placed = saved_groups.placements(memory_path)
    groups = _group_facets(memory_path, [row["id"] for _, row in tagged], placed)
    if flt.group:
        if flt.group not in {g["id"] for g in groups} | {saved_groups.OTHER, saved_groups.NONE}:
            raise UnknownFilter(flt.group)
        tagged = [(sid, row) for sid, row in tagged if _group_key(placed, row["id"]) == flt.group]

    kept = [row for _, row in tagged]
    latest = _newest(kept)
    kept = _find(memory_path, kept, flt.q)
    kept = _sort(memory_path, kept, flt.order)
    return {"sources": sources, "all": len(union), "streams": streams, "folders": folders,
            "authors": authors, "accounts": accounts, "within": len(tagged),
            "latest": latest, "kept": kept, "source_of": {row["id"]: sid for sid, row in tagged}, "groups": groups,
            "placed": placed}


def ids_of(memory_path: Path, flt: SavedFilter) -> list[str]:
    """Every save ``flt`` keeps, unpaged and in its order: what "select all" means for a removal of many (G245). The same
    set the grid shows and counts under that filter."""
    return [row["id"] for row in _select(Path(memory_path), flt)["kept"]]


def _find(memory_path: Path, rows: list[dict], q: str | None) -> list[dict]:
    """The find: the rows whose words match (the source pages' one search), then, G260 S8, the saves whose picture or
    page words the find is close to in the local vectors (``look_alikes.search``). Local; a Mac with no text model or
    picture index adds nothing; the find is never kept or logged."""
    words = channel_items.search_rows(memory_path, rows, q)
    if not (q and text_fold.fold(q).strip()) or len(words) == len(rows):
        return words
    from api.services import look_alikes

    try:
        by_look = {item["id"] for item in look_alikes.search(memory_path, str(q).strip(), None, 24)["items"]}
    except Exception:  # noqa: BLE001 — a find never fails for the vectors
        return words
    held = {row["id"] for row in words}
    return words + [row for row in rows if row["id"] in by_look and row["id"] not in held]


def _group_key(placed: dict[str, dict], save_id: str) -> str:
    return (placed.get(save_id) or {}).get("group") or saved_groups.NONE


def _group_facets(memory_path: Path, ids: list[str], placed: dict[str, dict]) -> list[dict]:
    """G260 S5 — his groups with how many of the filter's saves (before the group and the find) each holds, in the
    order he made them; then Other and the saves not in a group yet, always listed (each with its count)."""
    counts: dict[str, int] = {}
    for sid in ids:
        key = _group_key(placed, sid)
        counts[key] = counts.get(key, 0) + 1
    out = [{"id": g.id, "name": g.name, "technique": g.technique, "count": counts.get(g.id, 0)}
           for g in saved_groups.live_groups(memory_path)]
    for gid, name in ((saved_groups.OTHER, "Other"), (saved_groups.NONE, None)):
        out.append({"id": gid, "name": name, "technique": None, "count": counts.get(gid, 0)})
    return out


def read(memory_path: Path, flt: SavedFilter, *, offset: int = 0, limit: int = LIMIT_DEFAULT) -> dict:
    """One page of saves under ``flt``, with what the filter can move to next.

    The body: ``sources`` (each saved source holding anything: its id, label, mark, channel, count and newest day, newest
    first), ``all`` (every save, each once), and for a chosen source its ``streams`` and ``folders`` chips with their
    counts; then ``total`` (what the filter and the find keep), ``latest``, the page and its ``items`` — the items route's
    rows, each naming its ``source`` and, when it has one, its stored ``preview`` path. Raises :class:`UnknownFilter` for a source or stream this bank cannot list."""
    memory_path = Path(memory_path)
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), LIMIT_MAX))
    sel = _select(memory_path, flt)
    kept = sel["kept"]
    shown = kept[offset:offset + limit]
    pages = channel_items.media_pages(memory_path)
    items = []
    for row in channel_items.serve_rows(memory_path, shown):
        row["source"] = sel["source_of"].get(row["id"])
        if group := (sel["placed"].get(row["id"]) or {}).get("group"):
            row["group"] = group
        # The save's picture as Cicada stores it (`GET /entities/{id}/preview`), when it has one; never a provider URL.
        if row.get("kind") == "media" and (path := media_preview.served_path(memory_path, row["id"], pages.get(row["id"]) or {})):
            row["preview"] = path
        items.append(row)
    return {"filter": asdict(flt), "sources": sel["sources"], "all": sel["all"], "streams": sel["streams"],
            "folders": sel["folders"], "authors": sel["authors"], "accounts": sel["accounts"], "groups": sel["groups"], "total": len(kept), "within": sel["within"],
            "latest": sel["latest"], "offset": offset, "limit": limit, "items": items}
