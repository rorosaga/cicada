"""Pictures in the one meaning index (vision item 3, 2026-10-28; G195's first image slice).

The owner: "Video, images, articles, websites, audios, etc should be in the same embedding space with the Gemma model
we have for embeddings. All running locally." Text already lives in ``vector_index.db`` (entities, claims, episodes,
pending). This module adds **pictures as one more kind of that same file** — ``vec_images`` / ``meta_images`` beside
the others, stamped ``model:images`` / ``dim:images`` / ``recipe:images`` — embedded by EmbeddingGemma 2's image
encoder, which puts a picture in the text model's 768-wide space, so a text query is compared with pictures by one
cosine.

**Which pictures** (:func:`sources`) — only ones Cicada already holds, never a byte fetched for this:

* ``look`` — a saved look's screenshot (``design_refs``, in the bank);
* ``capture`` — the newest in-bank thumbnail of a saved site's captures (``site_captures``; a capture that showed the
  person's own account keeps its thumbnail outside the bank and is not indexed);
* ``preview`` — a saved link's, video's or paper's stored preview (``media_preview``, outside every bank);
* ``saved`` — a screenshot or photo the person saved from their phone (``saved_images``): the preview the phone made,
  else the picture as sent, both outside every bank;
* ``still`` — a YouTube video's stored still, for a saved video page or a watched day (``media_preview``'s
  ``watched/`` store, outside every bank). A still is YouTube's own picture for the id, never a frame: Cicada never
  downloads a video or derives a stream (G162). A watched day's still is indexed, never read by a model that writes
  memory (ruling 30: watch history is "found through the lexical and vector indexes").

**Derived and disposable.** Each row's ``hash`` is the picture's sha256 plus :func:`recipe` (the preprocessing: the
vision function's token budget and the sizing rule), so a changed picture, a new model or a new recipe re-embeds
exactly that row; deleting the file costs a re-embed and never a picture. The query is never logged.

**Scores (measured: ``benchmarks.perf.image_fusion`` on synthetic vectors, ``benchmarks.perf.image_index_build`` on
the real encoder).** A text query's cosine to a matching picture is below its cosine to an unrelated passage (the
modality gap), so a picture is scored against *its own kind*: its **lift**, ``cos − μ``, where μ is the query's exact
mean cosine over every picture — exact, and one dot product with the kind's mean vector (``stats_images``, written
with the table), so no query scans it. A picture is a hit only at ``lift ≥ LIFT_MIN``, so "nothing found" is an
answer. Reciprocal rank (the text kinds' fusion) was rejected: it put a picture in the top five of every
documents-only query. A z-score (lift over the query's own spread, DigUp's recipe) was rejected for the floor: on the
real encoder a query about nothing pictured has a tiny spread, which lifts its best unrelated picture to the z of a
right one; the undivided lift separates them.

**When it embeds.** Only :func:`refresh`, run by the background refresher (:func:`start_refresh`) — after the backend
starts, after a Sleep run ends, after the image encoder is installed, and a little after a new picture is stored —
never by Sleep, never while Sleep runs (it gives way between batches), never on a search. The vectors are made in the
picture child (``embed_worker.images``: lower priority, ≤ 4 cores, a memory ceiling), never in the backend, and only
where the person's click installed the image encoder. A search embeds only the query's words, with the text model
the table records — the image encoder is never loaded to search, so the prompt hook's 300 ms and the palette's prefix
pass never touch it (the prefix pass never reaches this module at all).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from loguru import logger

from api.services import oslock

KIND = "images"
#: A picture is a hit only when its cosine to the query is at least this far above the query's mean cosine over every
#: picture (its *lift*). Calibrated on the real image encoder (``benchmarks.perf.image_index_build``): a picture the
#: query describes lifts 0.10–0.15, a near miss (the right shape, another colour) ≈ 0.08, the best picture for a query
#: about nothing drawn ≤ 0.03.
LIFT_MIN = 0.06
#: Pictures embedded per step of a refresh; the refresh checks for Sleep between steps.
STEP = 16
#: A trigger after a picture is stored waits this long, so a burst of stored previews is one refresh.
SETTLE_S = 30.0
#: The two generations of the picture table. Search reads the one ``serving:images`` names; a model or preprocessing
#: change builds the other and swaps the pointer in one transaction, so search keeps the old pictures until the new
#: set is complete (the vector rail: "recall keeps the old table until the new one commits").
GENERATIONS = (KIND, f"{KIND}_alt")
SERVING_KEY = f"serving:{KIND}"


def recipe() -> str | None:
    """The preprocessing a picture's vector depends on besides its bytes and the model — the ONE stamp both picture
    stores use (``vision_embedder.fingerprint``: the recipe plus a reference picture through the real decoder, so a
    decoder change re-embeds too). None where the decoder cannot run here (then no picture is embedded either)."""
    from api.services import vision_embedder

    try:
        return vision_embedder.fingerprint()
    except Exception:  # noqa: BLE001 — no decoder, no picture vectors; what is stored stays
        return None


# --------------------------------------------------------------------------- what is indexed


@dataclass
class Picture:
    """One picture Cicada holds, and where it came from (all ids, never a path, on the wire)."""
    key: str                       # "<source>:<id>", the row's stable key
    source: str                    # look | capture | preview | still | frame | photo | saved
    path: Path
    title: str = ""
    entity_id: str | None = None
    episode_id: str | None = None
    video_id: str | None = None
    capture_id: str | None = None
    look_id: str | None = None
    day: str | None = None
    thumb: str = ""                # the API path the app (or a local agent) loads it from
    sha: str | None = None         # the content hash when the source already recorded one
    file_id: str | None = None     # a frame: the added video it was kept from (``media_files``)
    at: float | None = None        # a frame: its time in that video, seconds

    def meta(self) -> dict:
        out = {"source": self.source, "title": self.title, "thumb": self.thumb}
        for name in ("entity_id", "episode_id", "video_id", "capture_id", "look_id", "day", "file_id"):
            value = getattr(self, name)
            if value:
                out[name] = value
        if self.at is not None:
            out["at"] = self.at
        return out


def _looks(memory_path: Path) -> list[Picture]:
    from api.services import design_refs

    out = []
    for ref in design_refs.list_refs(memory_path):
        found = design_refs.image_file(memory_path, ref)
        if found is None:
            continue
        out.append(Picture(f"look:{ref.id}", "look", found[0], title=ref.title or ref.site or "A look",
                           entity_id=ref.entity or None, look_id=ref.id, day=(ref.captured or "")[:10] or None,
                           thumb=f"/design/{ref.id}/image", sha=(ref.image or {}).get("sha256") or None))
    return out


def _captures(memory_path: Path, names: dict[str, str]) -> list[Picture]:
    from api.services import site_captures

    root = Path(memory_path) / site_captures.CAPTURES_DIR
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and site_captures.ENTITY_RE.match(p.name)):
        for cap in site_captures.list_captures(memory_path, folder.name):
            thumb = cap.get("thumb") if isinstance(cap.get("thumb"), dict) else None
            path = site_captures.thumb_file(memory_path, (thumb or {}).get("file")) if thumb else None
            if path is None:
                continue
            out.append(Picture(f"capture:{folder.name}", "capture", path,
                               title=str(cap.get("title") or names.get(folder.name) or folder.name),
                               entity_id=folder.name, capture_id=cap["id"],
                               day=str(cap.get("captured_at") or "")[:10] or None,
                               thumb=f"/explore/captures/{folder.name}/{cap['id']}/thumb",
                               sha=str((thumb or {}).get("sha256") or "") or None))
            break   # the newest look only: an older one is history, not what the site looks like
    return out


def _media(memory_path: Path) -> tuple[list[Picture], dict[str, str]]:
    from api.services import bank_index, channel_items, logo_service, media_preview

    bank = logo_service.bank_name(Path(memory_path))
    out: list[Picture] = []
    names: dict[str, str] = {}
    for f in bank_index.files(Path(memory_path), "entities"):
        fm = f.frontmatter or {}
        names[f.stem] = str(fm.get("name") or f.stem)
        if fm.get("type") != "media" or fm.get("status") == "dropped":
            continue
        title = str(fm.get("name") or f.stem)
        stored = media_preview.stored_file(bank, f.stem)
        if stored is not None:
            out.append(Picture(f"preview:{f.stem}", "preview", stored, title=title, entity_id=f.stem,
                               thumb=media_preview.preview_path(f.stem, fm) or f"/entities/{f.stem}/preview"))
            continue
        source = media_preview.source_for(fm)
        if source is not None and source.kind == "local":
            # A book's cover from the person's own Apple Books copy: on this Mac already, served by the same route.
            from api.services import book_covers

            cover = book_covers.stored(bank, source.url)
            if cover is not None:
                out.append(Picture(f"preview:{f.stem}", "preview", cover, title=title, entity_id=f.stem,
                                   thumb=media_preview.preview_path(f.stem, fm) or f"/entities/{f.stem}/preview"))
            continue
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        url = str(fm.get("url") or media.get("url") or "")
        vid = media_preview.youtube_video_id(url) if url else None
        if vid and channel_items.is_saved_link_page(fm):
            still = media_preview.stored_still(bank, vid)
            if still is not None:
                out.append(Picture(f"still:{vid}", "still", still, title=title, entity_id=f.stem, video_id=vid,
                                   thumb=f"/sources/saved/{f.stem}/still"))
    return out, names


def _watched(memory_path: Path, have: set[str]) -> list[Picture]:
    """A watched day's videos whose still is already stored (a still is asked for only when the person opened that
    day). One row per video — its latest day — and none for a video a saved page already gave."""
    from api.services import bank_index, channel_items, history_index, logo_service, media_preview, video_urls, \
        watch_history

    bank = logo_service.bank_name(Path(memory_path))
    if not (media_preview._root(bank) / media_preview.WATCHED_DIR).is_dir():
        return []
    best: dict[str, Picture] = {}
    for f in bank_index.files(Path(memory_path), "episodes"):
        fm = f.frontmatter or {}
        if (str(fm.get("origin") or "") != watch_history.ORIGINS["youtube"] or fm.get("source_deleted_at")
                or history_index.kind(fm) == "month"):
            continue
        day = str(fm.get("watched_on") or fm.get("original_date") or "")[:10]
        for row in watch_history.stored_rows(Path(memory_path), fm)[:channel_items.DAY_VIDEOS_MAX]:
            if not isinstance(row, dict):
                continue
            ref = video_urls.resolve(str(row.get("url") or ""))
            if ref is None or ref.provider != "youtube" or f"still:{ref.video_id}" in have:
                continue
            seen = best.get(ref.video_id)
            if seen is not None and (seen.day or "") >= day:
                continue
            still = media_preview.stored_still(bank, ref.video_id)
            if still is None:
                continue
            best[ref.video_id] = Picture(
                f"still:{ref.video_id}", "still", still, title=str(row.get("title") or "A video you watched"),
                episode_id=f.stem, video_id=ref.video_id, day=day or None,
                thumb=f"/sources/watch-history/days/{f.stem}/videos/{ref.video_id}/thumbnail")
    return list(best.values())


def _saved(memory_path: Path) -> list[Picture]:
    """Pictures the person saved from their phone, by their save's episode (``saved_images``)."""
    from api.services import bank_index, saved_images

    out = []
    for f in bank_index.files(Path(memory_path), "episodes"):
        fm = f.frontmatter or {}
        if not saved_images.is_saved_image(fm) or fm.get("source_deleted_at"):
            continue
        path = saved_images.stored_preview(memory_path, fm) or saved_images.stored_original(memory_path, fm)
        if path is None:
            continue
        out.append(Picture(f"saved:{f.stem}", "saved", path, title=str(fm.get("title") or "A saved picture"),
                           episode_id=f.stem, day=str(fm.get("saved_at") or fm.get("timestamp") or "")[:10] or None,
                           thumb=saved_images.picture_path(f.stem)))
    return out


def sources(memory_path) -> list[Picture]:
    """Every picture this bank's records point at that is on this Mac now, one per key."""
    memory_path = Path(memory_path)
    media, names = _media(memory_path)
    pictures = [*_looks(memory_path), *_captures(memory_path, names), *media]
    pictures += _watched(memory_path, {p.key for p in pictures})
    pictures += _saved(memory_path)
    from api.services import media_files

    pictures += media_files.pictures(memory_path)   # frames kept from videos the person added (meaning index 2)
    seen: dict[str, Picture] = {}
    for p in pictures:
        seen.setdefault(p.key, p)
    return list(seen.values())


# --------------------------------------------------------------------------- the table


def _db(memory_path) -> Path:
    from api.services.vector_index import INDEX_DB_FILE

    return Path(memory_path) / INDEX_DB_FILE


def _connect(memory_path) -> sqlite3.Connection:
    from api.services.vector_index import SqliteVecIndexer

    return SqliteVecIndexer(Path(memory_path))._connect()


def _stamps(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        return dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
    except sqlite3.OperationalError:
        return {}


def _has_table(conn: sqlite3.Connection, gen: str = KIND) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"meta_{gen}",)).fetchone() is not None


def _serving(conn: sqlite3.Connection, stamps: dict[str, str] | None = None) -> str:
    """The generation search reads: the one ``serving:images`` names, else the first (a table written before
    generations, or none yet)."""
    gen = (stamps if stamps is not None else _stamps(conn)).get(SERVING_KEY) or KIND
    return gen if gen in GENERATIONS else KIND


def _rows(conn: sqlite3.Connection, gen: str = KIND) -> dict[str, tuple[int, str]]:
    if not _has_table(conn, gen):
        return {}
    return {key: (rowid, h) for rowid, key, h in conn.execute(f"SELECT rowid, key, hash FROM meta_{gen}")}


def _key_index(gen: str) -> str:
    # Not ``meta_<gen>…``: callers list a generation's tables by that prefix.
    return f"key_of_meta_{gen}"


def _one_row_per_key(conn: sqlite3.Connection, gen: str) -> int:
    """Heal a table that holds a key twice, keeping its newest row, then hold it to one row per key (a unique index).
    Two refreshes from two processes (the backend and an MCP server, say) once diffed against the same old snapshot
    and both wrote the same pictures: 585 keys twice on one bank (5 Dec, counts only), so search, the moments and
    look-alikes saw one save as two. The caller holds the write lock and commits. Returns the rows removed."""
    if not _has_table(conn, gen):
        return 0
    extra = [r for (r,) in conn.execute(
        f"SELECT rowid FROM meta_{gen} WHERE rowid NOT IN (SELECT max(rowid) FROM meta_{gen} GROUP BY key)")]
    for rowid in extra:
        conn.execute(f"DELETE FROM vec_{gen} WHERE rowid = ?", (rowid,))
        conn.execute(f"DELETE FROM meta_{gen} WHERE rowid = ?", (rowid,))
    conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {_key_index(gen)} ON meta_{gen}(key)")
    return len(extra)


@contextlib.contextmanager
def _refreshing(memory_path: Path):
    """One refresh per bank across PROCESSES, not only threads (``start_refresh``'s guard is per process): yields
    False, holding nothing, when another process is refreshing this bank's pictures now."""
    lock = _db(memory_path).with_name(_db(memory_path).name + ".images-refresh.lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        yield True   # a bank folder that cannot hold a lock file still refreshes; the unique key holds the line
        return
    try:
        try:
            oslock.flock(fd, oslock.LOCK_EX | oslock.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    finally:
        os.close(fd)   # closing releases the lock


def _drop(conn: sqlite3.Connection, gen: str) -> None:
    for table in (f"vec_{gen}", f"meta_{gen}", f"stats_{gen}"):
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    try:
        conn.executemany("DELETE FROM index_meta WHERE key = ?",
                         [(f"model:{gen}",), (f"dim:{gen}",), (f"recipe:{gen}",)])
    except sqlite3.OperationalError:
        pass


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _model_for_images() -> str | None:
    """The text model an image vector belongs to (EmbeddingGemma 2, at its full width), as ``vector_index`` names
    it — so a text query is embedded with the model the table records and shares recall's cached query vector."""
    from api.services import onnx_embedder, providers

    try:
        _fn, model = providers.cached_embed_fn_for_model(onnx_embedder.PREFERRED_ID)
    except Exception:  # noqa: BLE001 — no text model here, no picture vectors
        return None
    return model or None


def default_embedder() -> tuple[Callable[[list[bytes]], np.ndarray], str] | None:
    """``(fn(list[bytes]) -> [n, d], model)`` where the person installed the image encoder, else None. The vectors
    are made in the picture child (``embed_worker.images``); with the child off (the suite) in this process."""
    from api.services import embed_worker, onnx_embedder, vision_embedder

    if vision_embedder.folder() is None:
        return None
    model = _model_for_images()
    if model is None:
        return None
    if embed_worker.enabled():
        return embed_worker.images(onnx_embedder.PREFERRED_ID), model   # one picture child for every caller
    vision = vision_embedder.get()
    if vision is None:
        return None
    return embed_worker.picture_rows(vision.embed), model


class RefreshStopped(RuntimeError):
    """The refresh gave way (Sleep started). What was written stays; the next trigger goes on."""


def refresh(memory_path, embedder: tuple[Callable[[list[bytes]], np.ndarray], str] | None | str = "default", *,
            should_stop: Callable[[], bool] | None = None, limit: int | None = None,
            pictures: list[Picture] | None = None) -> dict:
    """Bring the picture table up to the pictures on this Mac: embed what is new or changed (at most ``limit``),
    drop rows whose picture is gone, rewrite the kind's mean. ``{"embedded", "reused", "removed", "failed", "total",
    "rebuilding"}``. Never raises for a picture; raises :class:`RefreshStopped` when ``should_stop`` says so between
    steps (what was written stays).

    **A new model or preprocessing never empties search.** The serving generation is diffed in place only while its
    stamps match; otherwise the other generation is built (resumed across stops when its stamps match) and, once it
    holds every picture, the ``serving:images`` pointer moves to it and the old one is dropped in one transaction.
    Until then search answers from the old generation (``rebuilding: 1`` says a build is under way).

    One run per bank across processes: while another process refreshes this bank, this call writes nothing and
    returns ``busy: 1``. A table that holds a key twice is healed first (``deduplicated``)."""
    memory_path = Path(memory_path)
    counts = {"embedded": 0, "reused": 0, "removed": 0, "failed": 0, "total": 0, "rebuilding": 0}
    with _refreshing(memory_path) as mine:
        if not mine:
            counts["busy"] = 1   # another process is at it now; its run covers these pictures
            return counts
        if embedder == "default":
            embedder = default_embedder()
        tag = recipe()
        if tag is None:
            embedder = None   # no decoder here: nothing can be embedded; keep what is stored
        pics = sources(memory_path) if pictures is None else pictures
        wanted: dict[str, tuple[Picture, str]] = {}
        for p in pics:
            sha = p.sha or _sha(p.path)
            if sha:
                wanted[p.key] = (p, sha[:32])
        return _refresh_locked(memory_path, embedder, tag, counts, wanted, should_stop, limit)


def _refresh_locked(memory_path: Path, embedder, tag, counts: dict, wanted, should_stop, limit) -> dict:
    from api.services.vector_index import _write_lock

    conn = _connect(memory_path)
    try:
        stamps = _stamps(conn)
        serving = _serving(conn, stamps)
        model = embedder[1] if embedder else None
        with _write_lock(_db(memory_path)):
            healed = sum(_one_row_per_key(conn, g) for g in GENERATIONS)
            conn.commit()
        if healed:
            counts["deduplicated"] = healed
            if _has_table(conn, serving):
                _write_moments(conn, memory_path, serving)

        def matches(gen: str) -> bool:
            return stamps.get(f"model:{gen}") == model and stamps.get(f"recipe:{gen}") == tag

        target = serving
        if embedder and _has_table(conn, serving) and not matches(serving):
            target = next(g for g in GENERATIONS if g != serving)
            counts["rebuilding"] = 1
            if _has_table(conn, target) and not matches(target):
                with _write_lock(_db(memory_path)):
                    _drop(conn, target)   # a build for an older model: start over
                    conn.commit()
        have = _rows(conn, target)
        gone = [k for k in have if k not in wanted]
        todo = [k for k, (_p, h) in wanted.items() if k not in have or have[k][1] != h]
        counts["reused"] = len(wanted) - len(todo)
        if limit is not None:
            todo = todo[: max(0, int(limit))]
        if not embedder:
            todo = []   # no encoder here: keep what is stored, only drop what is gone
        if target != serving:
            # Review of #506: a picture gone leaves the generation search reads NOW, before any embed (a stop for
            # Sleep, or a new generation that never fills, must not keep a deleted picture's title and path).
            served = _rows(conn, serving)
            stale = [k for k in served if k not in wanted]
            if stale:
                with _write_lock(_db(memory_path)):
                    for k in stale:
                        conn.execute(f"DELETE FROM vec_{serving} WHERE rowid = ?", (served[k][0],))
                        conn.execute(f"DELETE FROM meta_{serving} WHERE rowid = ?", (served[k][0],))
                    conn.commit()
                _write_moments(conn, memory_path, serving)
                counts["removed"] += len(stale)
        _embed_into(conn, memory_path, target, todo, wanted, have, embedder, model, tag, counts, should_stop)
        with _write_lock(_db(memory_path)):
            for k in gone:
                rowid = have[k][0]
                conn.execute(f"DELETE FROM vec_{target} WHERE rowid = ?", (rowid,))
                conn.execute(f"DELETE FROM meta_{target} WHERE rowid = ?", (rowid,))
            if target == serving:
                counts["removed"] += len(gone)
            # Metadata moves without its picture moving (a page renamed): refreshed in place, no embed.
            if _has_table(conn, target):
                for k, (p, h) in wanted.items():
                    if k in have and have[k][1] == h:
                        conn.execute(f"UPDATE meta_{target} SET metadata = ?, text = ? WHERE key = ?",
                                     (json.dumps(p.meta()), p.title, k))
            conn.commit()
        if target != serving:
            # Complete = every picture that can be embedded is in the new generation (one that failed is not waited
            # for; one a ``limit`` left out is).
            # Nothing left to embed (no pictures left, or every one fails under the new decoder) completes it too,
            # so the old generation never outlives what it describes.
            needed = set(wanted) - set(counts.get("_failed_keys", []))
            if not needed or (_has_table(conn, target) and set(_rows(conn, target)) >= needed):
                _swap(conn, memory_path, serving, target)
                counts["rebuilding"] = 0
        elif _has_table(conn, target) and (counts["embedded"] or counts["removed"]):
            _write_moments(conn, memory_path, target)
        live = _serving(conn)
        if _has_table(conn, live):
            counts["total"] = int(conn.execute(f"SELECT count(*) FROM meta_{live}").fetchone()[0])
    finally:
        conn.close()
    counts.pop("_failed_keys", None)
    return counts


def _look_vectors(memory_path: Path, todo: list[str], wanted, model, tag) -> dict[str, np.ndarray]:
    """``{content hash: vector}`` for the looks in ``todo`` whose current picture vector the design board already
    holds (``design_index.read_rows``: same bytes, a stamp current for EmbeddingGemma 2 and this fingerprint)."""
    from api.services import onnx_embedder, vision_embedder

    looks = [k for k in todo if k.startswith("look:")]
    if not looks or tag is None or model != onnx_embedder.PREFERRED_ID:
        return {}
    from api.services import design_index

    rows = design_index.read_rows(memory_path)
    out: dict[str, np.ndarray] = {}
    for key in looks:
        got = rows.get((key[len("look:"):], "image"))
        if got is None or str(got[0])[:32] != wanted[key][1]:
            continue
        if any(vision_embedder.stamp_current(got[1], base, tag)
               for base in (onnx_embedder.PREFERRED_BASE, onnx_embedder.PREFERRED_ID)):
            out[wanted[key][1]] = np.asarray(got[2], dtype=np.float32)
    return out


def _embed_into(conn, memory_path: Path, gen: str, todo: list[str], wanted, have, embedder, model, tag, counts,
                should_stop) -> None:
    from api.services.vector_index import _blob

    failed: list[str] = counts.setdefault("_failed_keys", [])
    # Pictures with the same bytes under two keys (a still saved and watched) are embedded once, and a look the
    # design board already embedded with this model and fingerprint is never embedded twice (meaning index 2).
    by_hash: dict[str, np.ndarray] = _look_vectors(memory_path, todo, wanted, model, tag)
    counts["reused_looks"] = len(by_hash)
    for start in range(0, len(todo), STEP):
        if should_stop is not None and should_stop():
            raise RefreshStopped("Sleep started")
        chunk = todo[start : start + STEP]
        fresh = [k for k in chunk if wanted[k][1] not in by_hash]
        blobs, ok_keys = [], []
        for k in fresh:
            try:
                blobs.append(wanted[k][0].path.read_bytes())
                ok_keys.append(k)
            except OSError:
                counts["failed"] += 1
                failed.append(k)
        if blobs:
            try:
                vecs = np.asarray(embedder[0](blobs), dtype=np.float32)
            except Exception as exc:  # noqa: BLE001 — the step waits for the next refresh
                logger.debug(f"image_index: a step didn't embed ({type(exc).__name__})")
                counts["failed"] += len(blobs)
                failed.extend(ok_keys)
                continue
            for k, v in zip(ok_keys, vecs):
                if v.size < 2 or not np.all(np.isfinite(v)):
                    counts["failed"] += 1
                    failed.append(k)
                    continue
                by_hash[wanted[k][1]] = v / max(float(np.linalg.norm(v)), 1e-12)
        rows = [(k, by_hash[wanted[k][1]]) for k in chunk if wanted[k][1] in by_hash]
        if rows:
            _write(conn, memory_path, gen, rows, wanted, have, model, tag, _blob)
            counts["embedded"] += len(rows)


def _write(conn, memory_path: Path, gen: str, rows, wanted, have, model: str, tag: str, blob) -> None:
    from api.services.vector_index import _write_lock

    dim = int(rows[0][1].size)
    with _write_lock(_db(memory_path)):
        if not _has_table(conn, gen):
            conn.execute(f"CREATE VIRTUAL TABLE vec_{gen} USING vec0(embedding float[{dim}] distance_metric=cosine)")
            conn.execute(f"CREATE TABLE meta_{gen} (rowid INTEGER PRIMARY KEY, text TEXT, metadata TEXT, key TEXT, "
                         f"hash TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS index_meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {_key_index(gen)} ON meta_{gen}(key)")
        for key, vec in rows:
            pic, h = wanted[key]
            have.pop(key, None)
            # Every row the table holds for this key NOW, not the run's snapshot of it: another writer may have
            # stored this picture since (the 585 doubled rows of 5 Dec).
            for (old,) in conn.execute(f"SELECT rowid FROM meta_{gen} WHERE key = ?", (key,)).fetchall():
                conn.execute(f"DELETE FROM vec_{gen} WHERE rowid = ?", (old,))
                conn.execute(f"DELETE FROM meta_{gen} WHERE rowid = ?", (old,))
            cur = conn.execute(f"INSERT INTO meta_{gen}(text, metadata, key, hash) VALUES (?, ?, ?, ?)",
                               (pic.title, json.dumps(pic.meta()), key, h))
            conn.execute(f"INSERT INTO vec_{gen}(rowid, embedding) VALUES (?, ?)", (cur.lastrowid, blob(vec)))
        # Only this kind's own stamps: the bank-wide ``model`` / ``dim`` name the text tables' build model.
        conn.executemany("INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)",
                         [(f"model:{gen}", model), (f"dim:{gen}", str(dim)), (f"recipe:{gen}", tag)])
        if _stamps(conn).get(SERVING_KEY) is None:
            conn.execute("INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)", (SERVING_KEY, gen))
        conn.commit()


def _swap(conn, memory_path: Path, old: str, new: str) -> None:
    """The finished generation becomes the one search reads, and the old one goes — one transaction."""
    from api.services.vector_index import _write_lock

    x = _all_vectors(conn, new)
    with _write_lock(_db(memory_path)):
        conn.execute("BEGIN IMMEDIATE")
        _put_mean(conn, new, x)
        conn.execute("INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?)", (SERVING_KEY, new))
        _drop(conn, old)
        conn.commit()
    _MOMENTS.clear()


def _all_vectors(conn: sqlite3.Connection, gen: str = KIND) -> np.ndarray:
    if not _has_table(conn, gen):
        return np.zeros((0, 0), dtype=np.float32)
    blobs = [b for (b,) in conn.execute(f"SELECT embedding FROM vec_{gen}")]
    if not blobs:
        return np.zeros((0, 0), dtype=np.float32)
    return np.stack([np.frombuffer(b, dtype=np.float32) for b in blobs])


def _put_mean(conn: sqlite3.Connection, gen: str, x: np.ndarray) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS stats_{gen} (name TEXT PRIMARY KEY, value BLOB)")
    if x.size:
        # The mean is all a search needs (a query's lift is its cosine minus ``q · mean``). The spread a z-score
        # would need is not stored: measured and rejected as a floor (module docstring).
        mu = np.asarray(x, dtype=np.float64).mean(axis=0).astype(np.float32)
        conn.executemany(f"INSERT OR REPLACE INTO stats_{gen}(name, value) VALUES (?, ?)",
                         [("n", str(x.shape[0]).encode()), ("mean", mu.tobytes())])
    else:
        conn.execute(f"DELETE FROM stats_{gen}")


def _write_moments(conn: sqlite3.Connection, memory_path: Path, gen: str = KIND) -> None:
    from api.services.vector_index import _write_lock

    x = _all_vectors(conn, gen)
    with _write_lock(_db(memory_path)):
        _put_mean(conn, gen, x)
        conn.commit()
    _MOMENTS.clear()


#: ``{(db path, generation): (mtime, n, mean)}`` — read once per write of the file, not once per query.
_MOMENTS: dict[tuple[str, str], tuple[float, int, np.ndarray]] = {}


def _read_moments(conn: sqlite3.Connection, memory_path: Path, gen: str | None = None) -> tuple[int, np.ndarray] | None:
    gen = gen or _serving(conn)
    path = str(_db(memory_path))
    try:
        stamp = os.stat(path).st_mtime
        wal = Path(path + "-wal")
        if wal.exists():
            stamp = max(stamp, wal.stat().st_mtime)
    except OSError:
        return None
    hit = _MOMENTS.get((path, gen))
    if hit is not None and hit[0] == stamp:
        return hit[1], hit[2]
    try:
        got = dict(conn.execute(f"SELECT name, value FROM stats_{gen}").fetchall())
    except sqlite3.OperationalError:
        return None
    if not {"n", "mean"} <= set(got):
        return None
    mu = np.frombuffer(got["mean"], dtype=np.float32)
    n = int(got["n"].decode())
    _MOMENTS[(path, gen)] = (stamp, n, mu)
    return n, mu


# --------------------------------------------------------------------------- search


#: A lone item (or a kind whose count is unknown) has no others to differ from, so it is judged by its cosine alone
#: against these floors, calibrated on the real EmbeddingGemma 2 (2026-10-29, the review of #529; synthetic recordings
#: and drawn pictures, as in `benchmarks.perf.image_index_build` and `media_index_build`): a query about a drawn
#: picture reaches 0.74–0.81 on it, the best picture for a query about anything else 0.53–0.60; a topic said in a
#: recording reaches 0.73–0.77 on its passage, a topic never said 0.55–0.62. Each floor sits between the two. Only
#: EmbeddingGemma 2's scale was measured: for any other model a lone item is never shown.
LONE_PICTURE_COSINE_MIN = 0.67
LONE_TEXT_COSINE_MIN = 0.68


def loo_lift(cos: float, mean: float, n: int) -> float | None:
    """An item's lift over the mean of the *other* ``n − 1`` items (leave one out): ``cos − (n·mean − cos)/(n − 1)``.
    Over many items it is the plain lift the floors were calibrated on; over a few it stops the item itself from
    dragging the mean up (2 passages: the plain lift halves the gap, so the right one never cleared the floor —
    found driving the app with two added files, 2026-10-29). ``None`` for a lone item or an unknown count: there is
    no lift, and :func:`clears` judges it by its cosine instead."""
    if n <= 1:
        return None
    return cos - (n * mean - cos) / (n - 1)


def clears(cos: float, mean: float, n: int, *, lift_min: float, lone_min: float | None) -> float | None:
    """The score a hit is shown with, or ``None`` when it isn't shown. Two or more items: its leave-one-out lift,
    shown at ``lift_min``. A lone item (or an unknown count, ``n ≤ 1``): never shown for free (review of #529 — a
    single look or recording answered every query) — its cosine must reach ``lone_min``, the absolute floor
    calibrated for the kind's model, and with no calibrated floor (``None``) it isn't shown at all."""
    lift = loo_lift(cos, mean, n)
    if lift is not None:
        return lift if lift >= lift_min else None
    if lone_min is None or cos < lone_min:
        return None
    return cos


def search(memory_path, query: str, *, top_k: int = 8, embed_fn=None) -> list[dict]:
    """Pictures for ``query``, best first: ``[{"key", "score" (the lift), "cosine", "metadata"}]``, only those at
    ``lift ≥ LIFT_MIN``, from the serving generation. ``[]`` with no picture table, no stored mean, or no text model
    for its query — never an error, never the image encoder, never the query in a log."""
    memory_path = Path(memory_path)
    query = (query or "").strip()
    if not query or not _db(memory_path).exists():
        return []
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return []
    try:
        stamps = _stamps(conn)
        gen = _serving(conn, stamps)
        if not _has_table(conn, gen):
            return []
        stats = _read_moments(conn, memory_path, gen)
        if stats is None:
            return []
        n, mu = stats
        model = stamps.get(f"model:{gen}")
        try:
            from api.services.vector_index import _cached_query_vector, _named

            if embed_fn is not None:
                qvec = np.asarray(embed_fn([query], is_query=True), dtype=np.float32)[0]
            elif _named(model):
                from api.services.providers import resolve_embed_fn_for_model

                fn, _m = resolve_embed_fn_for_model(model)
                qvec = _cached_query_vector(model, stamps.get(f"dim:{gen}"), query,
                                            lambda: np.asarray(fn([query], is_query=True), dtype=np.float32)[0])
            else:
                return []
            qvec = np.asarray(qvec, dtype=np.float32).reshape(-1)
        except Exception as exc:  # noqa: BLE001 — the class only (K9)
            logger.debug(f"image_index: the query didn't embed ({type(exc).__name__})")
            return []
        if qvec.size != mu.size:
            return []
        qvec = qvec / max(float(np.linalg.norm(qvec)), 1e-12)
        mean = float(qvec @ mu)
        from api.services.vector_index import _blob

        rows = conn.execute(
            f"SELECT v.distance, m.key, m.metadata FROM vec_{gen} v JOIN meta_{gen} m ON m.rowid = v.rowid "
            f"WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance", (_blob(qvec), int(max(1, top_k)))).fetchall()
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: search failed ({type(exc).__name__})")
        return []
    finally:
        conn.close()
    lone_min = LONE_PICTURE_COSINE_MIN if calibrated(model) else None
    out = []
    for distance, key, meta in rows:
        cos = 1.0 - float(distance)
        score = clears(cos, mean, n, lift_min=LIFT_MIN, lone_min=lone_min)
        if score is None:
            break
        out.append({"key": key, "score": round(score, 4), "cosine": round(cos, 4),
                    "metadata": json.loads(meta) if meta else {}})
    return out


# --------------------------------------------------------------------------- look-alikes (G260 S3)


#: A neighbour is shown only at this lift over the query save's mean cosine to every other save in the same space.
#: Measured on a copy of a real bank (5 Dec, counts only): over 4,391 saves' pictures and 5,676 saves' words, a random
#: other save lifts ≈ 0.00, the fifth-nearest 0.11–0.19 (p10–p90), the twentieth 0.09–0.16; at 0.08 a save with
#: nothing like it shows nothing.
NEIGHBOUR_LIFT_MIN = 0.08
#: One picture held by this many saves with different links is a site's placeholder (a default card, a "no image"
#: tile), not a look: it is never a neighbour, and a save showing it is matched by its words instead. The same for
#: words: saves that hold nothing but a site's stock title ("Instagram post") share one text and are never neighbours
#: by it (measured: 5 of 5 neighbours of such a save were others like it, all at one score).
PLACEHOLDER_SAVES = 3
NEIGHBOURS_MAX = 24
#: Two pictures this close are one picture (the same video's still under another link, a re-encoded copy): the save is
#: the same thing again, not a look-alike. Measured: a book series' covers sit at 0.85–0.90 to each other.
SAME_PICTURE_COSINE = 0.98


@dataclass
class _Space:
    """Every save's vector in one space (``images``: its picture; ``entities``: its page's words), unit length."""
    ids: list[str]
    hashes: list[str]
    thumbs: list[str]
    x: np.ndarray
    mean: np.ndarray
    row: dict[str, int]
    placeholder: frozenset[str] = frozenset()


#: ``{(db path, space): (signature, _Space)}``: the vectors are read again only when a row of the space changed (the
#: file's own stamp moves on every connection, so it cannot say).
_SPACES: dict[tuple[str, str], tuple[str, _Space]] = {}


def save_page(memory_path: Path, entity_id: str) -> dict | None:
    """A save's frontmatter as its markdown says now, or None when it is gone, dropped or not a save (the index may lag
    a delete)."""
    from api.services import markdown_parser

    try:
        fm = markdown_parser.parse(Path(memory_path) / "entities" / f"{entity_id}.md").frontmatter or {}
    except Exception:  # noqa: BLE001 — a page that does not parse is not shown
        return None
    return fm if fm.get("type") == "media" and fm.get("status") != "dropped" else None


def url_of(fm: dict | None) -> str:
    fm = fm or {}
    media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
    return str(fm.get("url") or media.get("url") or "").strip()


def _placeholders(memory_path: Path, ids: list[str], hashes: list[str]) -> frozenset[str]:
    holders: dict[str, list[str]] = {}
    for eid, h in zip(ids, hashes):
        holders.setdefault(h, []).append(eid)
    out = set()
    for h, eids in holders.items():
        if len(eids) >= PLACEHOLDER_SAVES:
            # Two pages of one link (the same save twice) share a picture rightly; different links sharing one do not.
            if len({url_of(save_page(memory_path, e)) or e for e in eids}) >= PLACEHOLDER_SAVES:
                out.add(h)
    return frozenset(out)


def _space(conn: sqlite3.Connection, memory_path: Path, name: str) -> _Space | None:
    """The saves' vectors in one space: ``images`` (the serving generation, one picture per save) or ``entities``
    (media pages' words). One small read of the rows' ids and hashes per call; the vectors only when those moved."""
    table = _serving(conn) if name == KIND else name
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"meta_{table}",)).fetchone() is None:
        return None
    picked: list[tuple[int, str, str, str]] = []
    seen: set[str] = set()
    for rowid, h, eid, kind, thumb in conn.execute(
            f"SELECT rowid, hash, json_extract(metadata, '$.entity_id'), json_extract(metadata, '$.type'), "
            f"json_extract(metadata, '$.thumb') FROM meta_{table} ORDER BY rowid"):
        if not eid or eid in seen or (name != KIND and kind != "media"):
            continue
        seen.add(eid)
        picked.append((int(rowid), str(eid), str(h or ""), str(thumb or "") if name == KIND else ""))
    if not picked:
        return None
    sig = hashlib.sha256("\n".join([table, *(f"{r}:{e}:{h}:{t}" for r, e, h, t in picked)]).encode()).hexdigest()
    key = (str(_db(memory_path)), name)
    hit = _SPACES.get(key)
    if hit is not None and hit[0] == sig:
        return hit[1]
    wanted = {r for r, *_ in picked}
    blobs = {int(r): b for r, b in conn.execute(f"SELECT rowid, embedding FROM vec_{table}") if int(r) in wanted}
    picked = [p for p in picked if p[0] in blobs]
    if not picked:
        return None
    ids = [e for _, e, _, _ in picked]
    hashes = [h for _, _, h, _ in picked]
    x = np.stack([np.frombuffer(blobs[r], dtype=np.float32) for r, *_ in picked]).astype(np.float32)
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    space = _Space(ids, hashes, [t for *_, t in picked], x, x.mean(axis=0), {e: i for i, e in enumerate(ids)},
                   _placeholders(memory_path, ids, hashes))
    _SPACES[key] = (sig, space)
    return space


def save_vectors(memory_path) -> dict[str, tuple[list[str], "np.ndarray"]]:
    """G260 S6 — the saves' unit vectors by space, for Sleep's sample: ``{"pictures": (ids, x), "words": (ids, x)}``, a
    space only when the index holds one. A site's placeholder picture is left out of ``pictures``. Reads only the
    derived index: nothing embedded, fetched or logged but an exception's class."""
    memory_path = Path(memory_path)
    out: dict[str, tuple[list[str], np.ndarray]] = {}
    if not _db(memory_path).exists():
        return out
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return out
    try:
        for label, name in (("pictures", KIND), ("words", "entities")):
            space = _space(conn, memory_path, name)
            if space is None:
                continue
            keep = [i for i, h in enumerate(space.hashes) if h not in space.placeholder]
            if keep:
                out[label] = ([space.ids[i] for i in keep], space.x[keep])
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: save vectors failed ({type(exc).__name__})")
    finally:
        conn.close()
    return out


#: ``{db path: (signature, (stamp, positions))}``: the look order is computed again only when the picture space moved.
_LOOK_ORDERS: dict[str, tuple[str, tuple[str, dict[str, int]]]] = {}


def look_order(memory_path) -> tuple[str, dict[str, int]]:
    """G260 S4 — "by look": a 1-D order of the saves by their pictures, so like sits next to like in
    any grid ordered that way (Sources › Saved, Graph › Grid). Each save with a picture in the index (a site's placeholder does not count) gets a
    position: its angle on the plane of the pictures' two main directions (the top two principal components of the
    unit vectors), the way a colour wheel orders hues. Returns ``(stamp, {entity_id: position})``; the stamp moves only
    when the picture space does (for an ETag), and is ``""`` with no index. Reads only the derived index: nothing
    embedded, fetched or logged but an exception's class."""
    memory_path = Path(memory_path)
    if not _db(memory_path).exists():
        return "", {}
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return "", {}
    try:
        space = _space(conn, memory_path, KIND)
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: look order failed ({type(exc).__name__})")
        return "", {}
    finally:
        conn.close()
    if space is None:
        return "", {}
    sig = (_SPACES.get((str(_db(memory_path)), KIND)) or ("",))[0]
    held = _LOOK_ORDERS.get(str(_db(memory_path)))
    if held is not None and held[0] == sig:
        return held[1]
    keep = [i for i, h in enumerate(space.hashes) if h not in space.placeholder]
    if len(keep) < 3:
        out = (sig[:16], {space.ids[i]: n for n, i in enumerate(keep)})
    else:
        x = space.x[keep].astype(np.float64)
        x -= x.mean(axis=0)
        _, vecs = np.linalg.eigh(x.T @ x)
        p = x @ vecs[:, -2:]
        angle = np.arctan2(p[:, 0], p[:, 1])
        ranked = sorted(range(len(keep)), key=lambda j: (float(angle[j]), space.ids[keep[j]]))
        out = (sig[:16], {space.ids[keep[j]]: n for n, j in enumerate(ranked)})
    _LOOK_ORDERS[str(_db(memory_path))] = (sig, out)
    return out


def neighbours(memory_path, entity_id: str, k: int = 8) -> dict:
    """Saves that look like the save ``entity_id``, best first, from every source: ``{"basis", "items": [{"entity_id",
    "score", "thumb"?}]}``.

    By its **picture** when it has one in the index (a site's placeholder does not count), against the other saves'
    pictures; else by its page's **words**, against the other saves' words (``basis`` says which; ``None`` when it has
    neither). Scored like :func:`search`: a neighbour's lift is its cosine minus the save's mean cosine to every
    other save in that space, shown only at ``NEIGHBOUR_LIFT_MIN``, so "nothing alike" is an answer. Never itself,
    never another page of its own link, never the same picture twice. Reads only the derived index and the pages it
    names: nothing embedded, nothing fetched, nothing logged but an exception's class."""
    memory_path = Path(memory_path)
    k = max(1, min(int(k or 8), NEIGHBOURS_MAX))
    if not _db(memory_path).exists():
        return {"basis": None, "items": []}
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return {"basis": None, "items": []}
    try:
        pictures = _space(conn, memory_path, KIND)
        words = None
        basis, space = None, None
        i = pictures.row.get(entity_id) if pictures else None
        if i is not None and pictures.hashes[i] not in pictures.placeholder:
            basis, space = "picture", pictures
        else:
            words = _space(conn, memory_path, "entities")
            i = words.row.get(entity_id) if words else None
            if i is not None and words.hashes[i] not in words.placeholder:
                basis, space = "words", words
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: neighbours failed ({type(exc).__name__})")
        return {"basis": None, "items": []}
    finally:
        conn.close()
    if space is None or len(space.ids) < 2:
        return {"basis": basis, "items": []}
    q = space.x[i]
    cos = space.x @ q
    n = len(space.ids)
    mean_others = (n * float(q @ space.mean) - float(cos[i])) / (n - 1)
    lift = cos - mean_others
    own_url = url_of(save_page(memory_path, entity_id))
    urls_seen = {own_url} if own_url else set()
    hashes_seen = {space.hashes[i]}
    items = []
    for j in np.argsort(-lift, kind="stable"):
        j = int(j)
        if lift[j] < NEIGHBOUR_LIFT_MIN:
            break
        if j == i:
            continue
        h = space.hashes[j]
        if h in hashes_seen or h in space.placeholder or cos[j] >= SAME_PICTURE_COSINE:
            continue
        eid = space.ids[j]
        fm = save_page(memory_path, eid)
        if fm is None:
            continue
        url = url_of(fm)
        if url and url in urls_seen:
            continue
        urls_seen.add(url)
        hashes_seen.add(h)
        item = {"entity_id": eid, "score": round(float(lift[j]), 4)}
        if space.thumbs[j]:
            item["thumb"] = space.thumbs[j]
        items.append(item)
        if len(items) >= k:
            break
    return {"basis": basis, "items": items}


# --------------------------------------------------------------------------- search the saves (G260 S8)


#: A hit's leave-one-out lift over the saves' own mean cosine, by what the query is matched to. Measured on a copy of a
#: real bank (5 Dec, counts only; 3,851 saves' pictures, 5,484 saves' words, EmbeddingGemma 2): for a topic that
#: is saved the best picture lifts 0.13–0.25 and the twelfth 0.09–0.13; for a query nothing was saved about (a
#: sentence, a number, gibberish) the best lifts 0.06–0.10, so 0.10 shows nothing for them. Words run higher (a page's
#: title is closer to a query than its picture): 0.14 keeps the few real hits and not the title-shaped noise gibberish matches.
QUERY_PICTURE_LIFT_MIN = 0.10
WORDS_LIFT_MIN = 0.14


def _query_vector(model: str | None, dim, query: str, embed_fn=None) -> np.ndarray | None:
    """The unit vector of ``query`` in ``model``'s text space, or None when this Mac has no such text model. Never
    fetches a model, never the network, never the query in a log (the class of an error only)."""
    try:
        from api.services.vector_index import _cached_query_vector, _named

        if embed_fn is not None:
            qvec = np.asarray(embed_fn([query], is_query=True), dtype=np.float32)[0]
        elif _named(model):
            from api.services.providers import resolve_embed_fn_for_model

            fn, _m = resolve_embed_fn_for_model(model)
            qvec = _cached_query_vector(model, dim, query,
                                        lambda: np.asarray(fn([query], is_query=True), dtype=np.float32)[0])
        else:
            return None
        qvec = np.asarray(qvec, dtype=np.float32).reshape(-1)
    except Exception as exc:  # noqa: BLE001 — the class only (K9)
        logger.debug(f"image_index: the query didn't embed ({type(exc).__name__})")
        return None
    if not np.all(np.isfinite(qvec)):
        return None
    return qvec / max(float(np.linalg.norm(qvec)), 1e-12)


def _save_rows(space: _Space | None, saves: set[str] | None) -> np.ndarray:
    """The rows of ``space`` that are saves with a real look (or real words): not a site's placeholder, and (when the
    saves' ids are known) a media page."""
    if space is None:
        return np.zeros(0, dtype=int)
    return np.array([i for i, (e, h) in enumerate(zip(space.ids, space.hashes))
                     if h not in space.placeholder and (saves is None or e in saves)], dtype=int)


def _lifted(space: _Space, rows: np.ndarray, q: np.ndarray, lift_min: float, *, lone_min: float | None) -> list[tuple[int, float]]:
    """``[(row, lift)]`` best first for the rows whose cosine to ``q`` lifts over the mean of the others."""
    if rows.size == 0 or q.size != space.x.shape[1]:
        return []
    x = space.x[rows]
    cos = x @ q
    mean = float(q @ x.mean(axis=0))
    out = []
    for j in np.argsort(-cos, kind="stable"):
        score = clears(float(cos[j]), mean, int(rows.size), lift_min=lift_min, lone_min=lone_min)
        if score is None:
            break
        out.append((int(rows[int(j)]), float(score)))
    return out


def _collect(memory_path: Path, hits: dict[str, dict], k: int) -> list[dict]:
    """Best first, at most ``k``: each a live save, one per link and one per picture."""
    items, urls_seen = [], set()
    for eid, hit in sorted(hits.items(), key=lambda kv: (-kv[1]["score"], kv[0])):
        fm = save_page(memory_path, eid)
        if fm is None:
            continue
        url = url_of(fm)
        if url and url in urls_seen:
            continue
        urls_seen.add(url)
        item = {"entity_id": eid, "score": round(hit["score"], 4), "via": sorted(hit["via"])}
        if hit.get("thumb"):
            item["thumb"] = hit["thumb"]
        items.append(item)
        if len(items) >= k:
            break
    return items


def search_saves(memory_path, query: str, k: int = 8, *, embed_fn=None) -> dict:
    """The saves a text ``query`` finds by what they look like and by what they say, best first: ``{"items":
    [{"entity_id", "score", "via": ["picture" | "words"], "thumb"?}]}``.

    By **picture**: the query's text vector against every save's picture vector (EmbeddingGemma 2's shared text and
    image space, the vectors look-alikes use), leave-one-out lift over the saves' own mean, shown at :data:`LIFT_MIN`.
    By **words**: the query against every save's page words, at :data:`WORDS_LIFT_MIN`. A save found both ways keeps its
    better score and says both. A site's placeholder is never a hit. Local and read-only: the text model is the one
    already on this Mac (nothing is fetched or embedded into the index), the query is never kept or logged."""
    memory_path = Path(memory_path)
    k = max(1, min(int(k or 8), NEIGHBOURS_MAX))
    query = (query or "").strip()
    if not query or not _db(memory_path).exists():
        return {"items": []}
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return {"items": []}
    hits: dict[str, dict] = {}
    try:
        stamps = _stamps(conn)
        pictures = _space(conn, memory_path, KIND)
        words = _space(conn, memory_path, "entities")
        saves = set(words.ids) if words is not None else None
        pic_model = stamps.get(f"model:{_serving(conn, stamps)}")
        qpic = _query_vector(pic_model, stamps.get(f"dim:{_serving(conn, stamps)}"), query, embed_fn) if pictures else None
        if qpic is not None and pictures is not None:
            lone = LONE_PICTURE_COSINE_MIN if calibrated(pic_model) else None
            for row, score in _lifted(pictures, _save_rows(pictures, saves), qpic, QUERY_PICTURE_LIFT_MIN, lone_min=lone):
                hits.setdefault(pictures.ids[row], {"score": score, "via": set(), "thumb": pictures.thumbs[row]})["via"].add("picture")
        if words is not None:
            w_model = stamps.get("model:entities")
            qw = qpic if (qpic is not None and w_model == pic_model) else _query_vector(
                w_model, stamps.get("dim:entities"), query, embed_fn)
            if qw is not None:
                for row, score in _lifted(words, _save_rows(words, saves), qw, WORDS_LIFT_MIN, lone_min=None):
                    hit = hits.setdefault(words.ids[row], {"score": score, "via": set(), "thumb": ""})
                    hit["score"] = max(hit["score"], score)
                    hit["via"].add("words")
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: saves search failed ({type(exc).__name__})")
        return {"items": []}
    finally:
        conn.close()
    return {"items": _collect(memory_path, hits, k)}


def search_saves_by_picture(memory_path, data: bytes, k: int = 8, *, embedder="default") -> dict:
    """The saves that look like a picture the person handed over (dropped, pasted, or sent by an agent), best first:
    ``{"basis": "picture" | None, "items": [...], "unavailable"?: "picture_model" | "unreadable"}``. The picture is embedded in the
    picture child with the encoder already on this Mac and scored like a look-alike (lift at
    :data:`NEIGHBOUR_LIFT_MIN`); a site's placeholder is never a hit. The bytes and their vector live for this call only:
    nothing is written, fetched or logged but an exception's class. No encoder installed answers
    ``unavailable: "picture_model"``: the model is fetched only on the person's own click, never here."""
    memory_path = Path(memory_path)
    k = max(1, min(int(k or 8), NEIGHBOURS_MAX))
    if embedder == "default":
        embedder = default_embedder()
    if embedder is None:
        return {"basis": None, "items": [], "unavailable": "picture_model"}
    if not _db(memory_path).exists():
        return {"basis": None, "items": []}
    try:
        fn, _model = embedder
        row = np.asarray(fn([bytes(data)]), dtype=np.float32).reshape(-1)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: the picture didn't embed ({type(exc).__name__})")
        return {"basis": None, "items": [], "unavailable": "unreadable"}
    if row.size < 2 or not np.all(np.isfinite(row)):
        return {"basis": None, "items": [], "unavailable": "unreadable"}
    q = row / max(float(np.linalg.norm(row)), 1e-12)
    try:
        conn = _connect(memory_path)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"image_index: no index ({type(exc).__name__})")
        return {"basis": None, "items": []}
    hits: dict[str, dict] = {}
    try:
        pictures = _space(conn, memory_path, KIND)
        words = _space(conn, memory_path, "entities")
        saves = set(words.ids) if words is not None else None
        if pictures is None:
            return {"basis": None, "items": []}
        seen: set[str] = set()
        for r, score in _lifted(pictures, _save_rows(pictures, saves), q, NEIGHBOUR_LIFT_MIN, lone_min=None):
            if pictures.hashes[r] in seen:
                continue
            seen.add(pictures.hashes[r])
            hits[pictures.ids[r]] = {"score": score, "via": {"picture"}, "thumb": pictures.thumbs[r]}
    except sqlite3.DatabaseError as exc:
        logger.debug(f"image_index: picture search failed ({type(exc).__name__})")
        return {"basis": None, "items": []}
    finally:
        conn.close()
    return {"basis": "picture", "items": _collect(memory_path, hits, k)}


def calibrated(model: str | None) -> bool:
    """Whether the lone-item cosine floors were measured on ``model``: EmbeddingGemma 2 at its full 768 width only — a
    cut-down width (``:256``) puts cosines on another scale (review of #529)."""
    from api.services import onnx_embedder

    return str(model or "") == onnx_embedder.PREFERRED_ID


def status(memory_path) -> dict:
    """``{"pictures": n, "model": ...}`` — how many pictures search reads now (0 with no table)."""
    db = _db(memory_path)
    if not db.exists():
        return {"pictures": 0}
    try:
        conn = _connect(memory_path)
        try:
            stamps = _stamps(conn)
            gen = _serving(conn, stamps)
            if not _has_table(conn, gen):
                return {"pictures": 0}
            n = int(conn.execute(f"SELECT count(*) FROM meta_{gen}").fetchone()[0])
            return {"pictures": n, "model": stamps.get(f"model:{gen}")}
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return {"pictures": 0}


# --------------------------------------------------------------------------- the background refresher


@dataclass
class _Runner:
    thread: threading.Thread | None = None
    again: bool = False
    timer: threading.Timer | None = None
    last: dict = field(default_factory=dict)


_RUNNERS: dict[str, _Runner] = {}
_RUNNERS_GUARD = threading.Lock()


def _sleep_running() -> bool:
    from api.services import sleep_cycle

    return sleep_cycle.get_sleep_state().status == "running"


def start_refresh(memory_path, *, delay_s: float = 0.0, even_empty: bool = False) -> bool:
    """Refresh the meaning index's pictures — and the words of added recordings (``media_files``) — in the
    background: one run per bank at a time (a trigger during a run runs once more after it), never while Sleep runs
    (the end of the run triggers it again), and only where there is something to do here: the image encoder is
    installed, or the person added a recording. ``delay_s`` waits first, folding a burst of triggers into one run.
    Never raises."""
    try:
        from api.services import media_files, vision_embedder

        # ``even_empty``: the last added file was just deleted — its vectors still need to leave.
        if not even_empty and vision_embedder.folder() is None and not media_files.any_files(memory_path):
            return False
    except Exception:  # noqa: BLE001
        return False
    key = str(Path(memory_path).resolve())
    with _RUNNERS_GUARD:
        runner = _RUNNERS.setdefault(key, _Runner())
        if runner.thread is not None and runner.thread.is_alive():
            runner.again = True
            return False
        if delay_s > 0:
            if runner.timer is not None and runner.timer.is_alive():
                return False
            runner.timer = threading.Timer(delay_s, start_refresh, args=(memory_path,))
            runner.timer.daemon = True
            runner.timer.start()
            return True
        if _sleep_running():
            return False
        runner.thread = threading.Thread(target=_run, args=(Path(memory_path), runner), name="cicada-image-index",
                                         daemon=True)
        runner.thread.start()
    return True


def _run(memory_path: Path, runner: _Runner) -> None:
    started = time.monotonic()
    while True:
        runner.again = False
        try:
            from api.services import media_files
            from api.services.vector_index import IndexSyncStopped

            runner.last = refresh(memory_path, should_stop=_sleep_running)
            if runner.last.get("busy"):
                # Another process holds this bank's refresh: look again once it has had time to finish.
                with _RUNNERS_GUARD:
                    runner.timer = threading.Timer(SETTLE_S, start_refresh, args=(memory_path,))
                    runner.timer.daemon = True
                    runner.timer.start()
                return
            if runner.last.get("embedded") or runner.last.get("removed"):
                logger.info(f"image_index: {runner.last['embedded']} picture(s) embedded, "
                            f"{runner.last['removed']} removed, {runner.last['total']} in all "
                            f"({time.monotonic() - started:.0f}s)")
            try:
                words = media_files.refresh_text(memory_path, should_stop=_sleep_running)
            except IndexSyncStopped:
                raise RefreshStopped("Sleep started") from None
            if words.get("embedded") or words.get("removed"):
                logger.info(f"image_index: {words['embedded']} passage(s) of added recordings embedded, "
                            f"{words['removed']} removed")
        except RefreshStopped:
            logger.info("image_index: gave way to Sleep; it goes on when the run ends")
            return
        except Exception as exc:  # noqa: BLE001 — the next trigger tries again
            logger.debug(f"image_index: refresh skipped ({type(exc).__name__})")
            return
        if not runner.again or _sleep_running():
            return
