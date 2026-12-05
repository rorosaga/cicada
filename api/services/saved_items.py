"""G260 S2 (owner 2026-12-05: "SAVED becomes an extension of SOURCES") — every save, from every source, in one list.

`GET /saved/items` reads this: what the person saved on purpose (the Sources overview's ``saved`` rows), filtered by one
:class:`SavedFilter` — the source, one of its streams, one of its folders, the order and the find — that Graph › Map,
Graph › Grid and Sources › Saved will share, so a filter set on one travels to the others unchanged.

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

from api.services import channel_items, id_utils, media_preview, source_overview, source_streams, text_fold

#: Folded into the route's ETag; bump it when the body changes for the same bank files.
SHAPE = "saved-items-1"
#: How the grid is ordered. "By look" (the local picture vectors, G260 S3/S4) is not here until it exists.
ORDERS = ("newest", "oldest")
LIMIT_DEFAULT = 60
LIMIT_MAX = channel_items.LIMIT_MAX
#: The most folder chips one source offers; the rest are reached through the find.
FOLDERS_MAX = 40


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

    def key(self) -> str:
        """One stable line for the ETag (the find rides it, never a log)."""
        return "|".join(str(v or "") for v in (self.source, self.stream, self.folder, self.order, self.q))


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
    for row in rows:
        seen = set()
        for name in _folder_names(row, pages, eps):
            key = text_fold.fold(str(name)).strip().casefold()
            if not key or key in streams or key in seen:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
            shown.setdefault(key, str(name).strip())
    ordered = sorted(counts, key=lambda k: (-counts[k], shown[k].casefold()))
    return [{"name": shown[k], "count": counts[k]} for k in ordered[:FOLDERS_MAX]]


def _sort(rows: list[dict], order: str) -> list[dict]:
    if order == "oldest":
        return sorted(rows, key=lambda r: (r["_sort"], r["title"].casefold(), r["id"]))
    return sorted(rows, key=lambda r: (-r["_sort"], r["title"].casefold(), r["id"]))


def read(memory_path: Path, flt: SavedFilter, *, offset: int = 0, limit: int = LIMIT_DEFAULT) -> dict:
    """One page of saves under ``flt``, with what the filter can move to next.

    The body: ``sources`` (each saved source holding anything: its id, label, mark, channel, count and newest day, newest
    first), ``all`` (every save, each once), and for a chosen source its ``streams`` and ``folders`` chips with their
    counts; then ``total`` (what the filter and the find keep), ``latest``, the page and its ``items`` — the items route's
    rows, each naming its ``source`` and, when it has one, its stored ``preview`` path. Raises :class:`UnknownFilter` for a source or stream this bank cannot list."""
    memory_path = Path(memory_path)
    if flt.order not in ORDERS:
        raise UnknownFilter(flt.order)
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), LIMIT_MAX))
    listed = _sources(memory_path)

    sources = []
    union: dict[str, tuple[str, dict]] = {}
    for spec, rows in listed:
        if not rows:
            continue
        sources.append({"id": spec.id, "label": spec.label, "mark": spec.mark, "channel": _channel(spec),
                        "count": len(rows), "latest": channel_items.latest(rows)})
        for row in rows:
            union.setdefault(row["id"], (spec.id, row))
    sources.sort(key=lambda s: (s["latest"] or "", s["count"]), reverse=True)   # a source with no day goes last

    streams: list[dict] = []
    folders: list[dict] = []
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
        folders = _folder_facets(memory_path, spec, rows)
        if flt.folder and text_fold.fold(flt.folder).strip():
            rows = channel_items.filtered_rows(memory_path, channel, stream=flt.stream, folder=flt.folder)
        tagged = [(spec.id, row) for row in rows]
    else:
        if flt.stream:
            raise UnknownFilter(flt.stream)   # a stream is always one source's
        tagged = list(union.values())

    everything = len(tagged)
    kept = [row for _, row in tagged]
    latest = channel_items.latest(kept)
    kept = channel_items.search_rows(memory_path, kept, flt.q)
    kept = _sort(kept, flt.order)
    shown = kept[offset:offset + limit]
    source_of = {row["id"]: sid for sid, row in tagged}
    pages = channel_items.media_pages(memory_path)
    items = []
    for row in channel_items.serve_rows(memory_path, shown):
        row["source"] = source_of.get(row["id"])
        # The save's picture as Cicada stores it (`GET /entities/{id}/preview`), when it has one; never a provider URL.
        if row.get("kind") == "media" and (path := media_preview.served_path(memory_path, row["id"], pages.get(row["id"]) or {})):
            row["preview"] = path
        items.append(row)
    return {"filter": asdict(flt), "sources": sources, "all": len(union), "streams": streams, "folders": folders,
            "total": len(kept), "within": everything, "latest": latest, "offset": offset, "limit": limit,
            "items": items}
