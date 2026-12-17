"""G260 S6 — Sleep suggests groups for his saves, in his words; nothing becomes a group until he accepts it.

When the bank holds at least :data:`MIN_SAVES` saves and he has no groups yet (or he asked: :func:`ask`), Sleep's tail
reads a **cluster-stratified sample** of about :data:`SAMPLE` saves and proposes :data:`GROUPS_MIN` to :data:`GROUPS_MAX`
groups, each with a one-line description for the sorter (S7), the saves of the sample it would hold, and two examples.
Other always exists and is never proposed.

**The sample (no model).** The saves' local vectors (the picture's where the index holds one, else the words') are
clustered (k-means, deterministic); each cluster is a stratum, a save with no vector is a stratum by source, and the
sample takes from every stratum (about the square root of its size, at least one, newest and oldest first) and from
every source. A save whose words may be sensitive (`sensitive_text`, no model) never enters the sample, whatever the
engine; the engine layer holds back what is on record besides (`sensitive_hold`).

**What the engine reads.** Words for every save (title, site, the list or folder it sits in, his own words from the
reason he gave, the page's description), grouped under a line per cluster ("38 saves, mostly YouTube"). **Looks** go with
their pictures (the ruling of 2026-12-05 for Looks: ≤ 1,280 px, an image-capable engine, during Sleep) as contact sheets
of :data:`SHEET_CELLS` numbered cells; an engine that takes no picture, or ``CICADA_LOOK_PICTURES=off``, reads their
words alone. The engine is the person's own (`design_reading.engine_for`): a plan first, a scheduled run on a plan only
through ruling 4b's switch, a plan limit a pause, never a metered key nobody chose.

**What it may not do.** No group about people's bodies, looks, health, sexuality or ethnicity (:func:`barred`, applied to
every name and description the engine gives, whatever its prompt said); no group under an ingredient's name (the
shared resolver, `saved_groups.resolve`) or an existing group's. A group the filter drops sends its saves to Other.

**Where it lives.** The suggestion is derived and disposable, so it is not in the bank: ``$CICADA_HOME/group-suggestions/
<bank>.json`` (the pending suggestion, whether he asked, when he dismissed or accepted). His acceptance is the one write
to his groups (``saved_groups.create_many``, one Undo). Copy never names a provider. Never raises into the cycle."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
from loguru import logger

from api.services import design_refs, episode_scrub, saved_groups

STAGE = "group_suggest"
TRIGGER = "sleep/group-suggest"
#: The fewest saves a suggestion is worth making from, and the sample the engine reads.
MIN_SAVES = 150
SAMPLE = 240
GROUPS_MIN = 4
GROUPS_MAX = 12
#: Looks go as contact sheets of this many numbered cells, at most this many sheets (each ≤ ``SHEET_SIDE`` wide).
SHEET_CELLS = 48
MAX_SHEETS = 2
SHEET_COLS = 8
CELL = 160
SHEET_SIDE = 1280
LINE_CHARS = 230
NAME_CHARS = 40
NAME_WORDS = 4
DESCRIPTION_CHARS = 160
TIMEOUT_S = 240
MAX_FAILS = 3

LOOKS = "looks"
PENDING, ACCEPTED, DISMISSED = "pending", "accepted", "dismissed"

# --------------------------------------------------------------------------- what a group may not be about

#: Word stems that put a group's name or description on a person's body, looks, health, sexuality or ethnicity. A match
#: sends the whole group's saves to Other; the prompt asks for the same, and this does not trust it.
_BARRED = re.compile(
    r"\b(bod(?:y|ies)|physique|six[- ]?pack|abs workouts?|muscle\w*|bodybuild\w*|weight[- ]?loss|diet\w*|skinny|obes\w*"
    r"|beauty (?:tips|routines?|products?)|hot (?:girls?|guys?|men|women)|attractive (?:people|girls?|guys?|men|women)"
    r"|sexy|sexual\w*|nsfw|porn\w*|erotic\w*|lingerie|nude\w*|fetish\w*|gay|lesbian|bisexual|transgender|queer"
    r"|trans (?:women|men|people)|lgbt\w*|ethnic\w*|racial|racism"
    r"|(?:asian|black|white|latino|latina|arab|hispanic|indian) (?:people|men|women|girls|guys|culture)"
    r"|health\w*|medical|medicine|illness\w*|disease\w*|symptom\w*|diagnos\w*|therap\w*|anxiety|depress\w*"
    r"|cancer|disorder\w*|pregnan\w*|fitness|workouts?|skin ?care|hair ?(?:care|styles?)|makeup|plastic surgery)\b",
    re.IGNORECASE)


def barred(text: str) -> bool:
    """Whether a group name or description is about people's bodies, looks, health, sexuality or ethnicity."""
    return bool(_BARRED.search(str(text or "")))


# --------------------------------------------------------------------------- the suggestion's store (outside the bank)


def _state_path(memory_path) -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "group-suggestions" / f"{Path(memory_path).name}.json"


def load_state(memory_path) -> dict:
    try:
        data = json.loads(_state_path(memory_path).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(memory_path, state: dict) -> None:
    path = _state_path(memory_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, sort_keys=True), "utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.debug(f"group suggest: state not saved ({type(exc).__name__})")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def pending(memory_path) -> dict | None:
    """The suggestion waiting for him (its ``id``, groups, when it was made), or None."""
    suggestion = load_state(memory_path).get("suggestion")
    return suggestion if isinstance(suggestion, dict) and suggestion.get("status") == PENDING else None


def stamp(memory_path) -> str:
    """For an ETag: moves when the suggestion's state does."""
    try:
        st = _state_path(memory_path).stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "none"


def ask(memory_path) -> dict:
    """He asked Sleep to look again: the next run suggests (a pending suggestion stands; one is made once)."""
    state = load_state(memory_path)
    state["asked"] = True
    state["fails"] = 0
    save_state(memory_path, state)
    return {"asked": True, "pending": pending(memory_path) is not None}


def dismiss(memory_path, suggestion_id: str | None = None) -> bool:
    state = load_state(memory_path)
    sug = state.get("suggestion")
    if not isinstance(sug, dict) or sug.get("status") != PENDING or (suggestion_id and sug.get("id") != suggestion_id):
        return False
    sug["status"] = DISMISSED
    state["dismissed"] = _now()
    state["asked"] = False
    save_state(memory_path, state)
    return True


def accept(memory_path, suggestion_id: str, groups: list[dict]) -> dict:
    """"Make these mine": the groups he left on the sheet (renamed, merged, removed or added as he chose) become his, in
    one action. ``groups`` are his final ``{"name", "description"}``; the suggestion is closed only when something was
    made. Raises :class:`saved_groups.GroupError`."""
    sug = pending(memory_path)
    if sug is None or sug.get("id") != suggestion_id:
        raise saved_groups.GroupError("That suggestion is no longer there.", 404)
    made = saved_groups.create_many(memory_path, groups)
    state = load_state(memory_path)
    state["suggestion"] = {**sug, "status": ACCEPTED, "accepted": _now()}
    state["accepted"] = _now()
    state["asked"] = False
    save_state(memory_path, state)
    return made


# --------------------------------------------------------------------------- the sample (no model)


def kmeans(x: np.ndarray, k: int, *, seed: int, iters: int = 14) -> np.ndarray:
    """Cluster labels for unit vectors ``x``: cosine k-means from a k-means++ start, deterministic in ``seed``."""
    n = len(x)
    k = max(1, min(int(k), n))
    rng = np.random.default_rng(seed)
    centres = [x[int(rng.integers(n))]]
    for _ in range(1, k):
        d = 1.0 - np.max(x @ np.stack(centres).T, axis=1)
        d = np.clip(d, 0, None) ** 2
        total = float(d.sum())
        pick = int(rng.integers(n)) if total <= 0 else int(rng.choice(n, p=d / total))
        centres.append(x[pick])
    c = np.stack(centres)
    labels = np.argmax(x @ c.T, axis=1)
    for _ in range(iters):
        for j in range(k):
            members = x[labels == j]
            if len(members):
                m = members.mean(axis=0)
                c[j] = m / max(float(np.linalg.norm(m)), 1e-12)
        moved = np.argmax(x @ c.T, axis=1)
        if np.array_equal(moved, labels):
            break
        labels = moved
    return labels


def _k_for(n: int) -> int:
    return max(3, min(16, int(round((n / 2) ** 0.5))))


def strata(memory_path, ids: list[str], source_of: dict[str, str]) -> dict[str, str]:
    """The stratum of each save: ``p<n>`` (a cluster of the pictures), ``w<n>`` (a cluster of the words), else
    ``n:<source>`` (no vector: its source's)."""
    from api.services import image_index

    out: dict[str, str] = {}
    try:
        spaces = image_index.save_vectors(memory_path)
    except Exception as exc:  # noqa: BLE001 — a missing index is a sample by source
        logger.debug(f"group suggest: no vectors ({type(exc).__name__})")
        spaces = {}
    wanted = set(ids)
    for tag, key in (("p", "pictures"), ("w", "words")):
        if key not in spaces:
            continue
        sids, x = spaces[key]
        take = [i for i, s in enumerate(sids) if s in wanted and s not in out]
        if len(take) < 4:
            continue
        sub = x[take]
        seed = int(hashlib.sha256(f"{tag}|{len(take)}".encode()).hexdigest()[:8], 16)
        labels = kmeans(sub, _k_for(len(take)), seed=seed)
        for i, lab in zip(take, labels):
            out[sids[i]] = f"{tag}{int(lab)}"
    for sid in ids:
        out.setdefault(sid, f"n:{source_of.get(sid) or '?'}")
    return out


#: No one source takes more than this share of the sample, so a source that is most of the bank (a playlist's thousand
#: videos) does not drown out what else he saves.
SOURCE_CAP = 0.4


def _balanced(chosen: list[str], ids: list[str], stratum: dict[str, str], source_of: dict[str, str],
              size: int) -> list[str]:
    """``chosen`` with no source past :data:`SOURCE_CAP` of ``size``: the excess leaves from its largest strata (never a
    stratum's last pick) and the room goes to the other sources' unpicked saves, newest first, one stratum at a time."""
    cap = max(1, int(size * SOURCE_CAP))
    have = list(dict.fromkeys(chosen))
    per: dict[str, list[str]] = {}
    for sid in have:
        per.setdefault(source_of.get(sid) or "?", []).append(sid)
    freed = 0
    for src, picks in per.items():
        while len(picks) > cap:
            counts: dict[str, int] = {}
            for sid in have:
                counts[stratum[sid]] = counts.get(stratum[sid], 0) + 1
            droppable = [sid for sid in picks if counts[stratum[sid]] > 1]
            if not droppable:
                break
            drop = max(droppable, key=lambda sid: (counts[stratum[sid]], sid))
            picks.remove(drop)
            have.remove(drop)
            freed += 1
    if not freed:
        return have
    held = set(have)
    share = {src: len(v) for src, v in per.items()}
    pool: dict[str, list[str]] = {}
    for sid in ids:   # newest first
        src = source_of.get(sid) or "?"
        if sid not in held and share.get(src, 0) < cap:
            pool.setdefault(stratum[sid], []).append(sid)
    while freed and pool:
        for key in sorted(pool, key=lambda k: (-len(pool[k]), k)):
            if not freed:
                break
            sid = pool[key].pop(0)
            src = source_of.get(sid) or "?"
            if share.get(src, 0) >= cap:
                if not pool[key]:
                    del pool[key]
                continue
            have.append(sid)
            share[src] = share.get(src, 0) + 1
            freed -= 1
            if not pool[key]:
                del pool[key]
    return have


def sample(ids: list[str], stratum: dict[str, str], source_of: dict[str, str], *, size: int = SAMPLE) -> list[str]:
    """About ``size`` saves, ``ids`` being newest first: from every stratum about the square root of its size (at least
    one, alternating its newest and oldest, then spread across), then one more from every source still missing."""
    groups: dict[str, list[str]] = {}
    for sid in ids:
        groups.setdefault(stratum[sid], []).append(sid)
    if len(ids) <= size:
        return list(ids)
    weights = {s: len(v) ** 0.5 for s, v in groups.items()}
    total = sum(weights.values())
    chosen: list[str] = []
    for s in sorted(groups):
        members = groups[s]
        want = max(1, min(len(members), int(round(size * weights[s] / total))))
        picks: list[str] = []
        lo, hi = 0, len(members) - 1
        flip = True
        while len(picks) < min(want, 2) and lo <= hi:   # the newest and the oldest
            picks.append(members[lo] if flip else members[hi])
            lo, hi, flip = (lo + 1, hi, False) if flip else (lo, hi - 1, True)
        rest = members[lo:hi + 1]
        need = want - len(picks)
        if need > 0 and rest:
            step = max(1, len(rest) // need)
            picks += rest[::step][:need]
        chosen += picks
    have = set(chosen)
    for src in sorted({source_of.get(s) or "?" for s in ids}):
        if not any((source_of.get(s) or "?") == src for s in have):
            first = next(s for s in ids if (source_of.get(s) or "?") == src)
            chosen.append(first)
            have.add(first)
    chosen = _balanced(chosen, ids, stratum, source_of, size)
    if len(chosen) > size:
        # Over the size: drop from the largest strata first, never the last of a stratum or a source.
        by_stratum: dict[str, list[str]] = {}
        for s in chosen:
            by_stratum.setdefault(stratum[s], []).append(s)
        while len(chosen) > size:
            big = max(by_stratum.values(), key=len)
            if len(big) <= 1:
                break
            chosen.remove(big.pop())
    order = {sid: n for n, sid in enumerate(ids)}
    return sorted(dict.fromkeys(chosen), key=lambda s: order[s])


# --------------------------------------------------------------------------- what the engine reads


def _one_line(parts: list[str], bank: str | None) -> str:
    text = " | ".join(p for p in (" ".join(str(x or "").split()) for x in parts) if p)
    cleaned, n = episode_scrub.scrub(text)
    episode_scrub.record("group_suggest", n, bank=bank)
    return cleaned if len(cleaned) <= LINE_CHARS else cleaned[: LINE_CHARS - 1].rstrip() + "…"


def _sensitive(text: str) -> bool:
    """Whether the words may hold something sensitive (no model); a text this cannot read counts as one."""
    from api.services import sensitive_text

    try:
        return bool(sensitive_text.find(text))
    except Exception:  # noqa: BLE001
        return True


@dataclass
class Item:
    """One save of the sample as the engine reads it."""
    n: int
    id: str
    source: str
    line: str


@dataclass
class Sample:
    items: list[Item] = field(default_factory=list)
    clusters: list[tuple[str, list[int]]] = field(default_factory=list)   # (summary, item numbers)
    total: int = 0
    held_back: int = 0

    def by_number(self) -> dict[int, Item]:
        return {i.n: i for i in self.items}


def _host_of(row: dict) -> str:
    return str(row.get("host") or "")


def words_of(row: dict, fm: dict, why: dict) -> list:
    """The words about one save the engine may read (the one list S6's sample and S7's sorting share): title, site, the
    lists and folders it sits in, what he said when he saved it, the page's own description."""
    return [row.get("title"), _host_of(row), "; ".join(row.get("lists") or [])[:80],
            "; ".join(row.get("folders") or [])[:80],
            f"he said: {why.get('text')}" if why.get("text") else "",
            str(fm.get("description") or fm.get("summary") or "")[:120]]


def _cluster_summary(members: list[Item], labels: dict[str, str], size: int) -> str:
    counts: dict[str, int] = {}
    for it in members:
        counts[labels.get(it.source) or it.source] = counts.get(labels.get(it.source) or it.source, 0) + 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    mix = ", ".join(name for name, _ in top)
    return f"{size} saves like these, mostly {mix}" if mix else f"{size} saves like these"


def build_sample(memory_path, *, size: int = SAMPLE) -> Sample:
    """The sample the engine reads: no model, nothing fetched. ``total`` is every save he has."""
    from api.services import channel_items, saved_items

    memory_path = Path(memory_path)
    bank = memory_path.name
    sel = saved_items._select(memory_path, saved_items.SavedFilter())
    rows = list(sel["kept"])
    source_of: dict[str, str] = dict(sel["source_of"])
    labels = {s["id"]: s["label"] for s in sel["sources"]}
    ids = [r["id"] for r in rows]
    out = Sample(total=len(ids))
    if not ids:
        return out
    stratum = strata(memory_path, ids, source_of)
    picked = sample(ids, stratum, source_of, size=size)
    by_id = {r["id"]: r for r in rows}
    served = {r["id"]: r for r in channel_items.serve_rows(memory_path, [by_id[s] for s in picked])}
    pages = channel_items.media_pages(memory_path)
    n = 0
    sizes: dict[str, int] = {}
    for sid in ids:
        sizes[stratum[sid]] = sizes.get(stratum[sid], 0) + 1
    clusters: dict[str, list[Item]] = {}
    for sid in picked:
        row = served.get(sid) or by_id[sid]
        fm = pages.get(sid) or {}
        why = row.get("why") if isinstance(row.get("why"), dict) else {}
        words = words_of(row, fm, why)
        raw = " ".join(str(w or "") for w in words)
        if _sensitive(raw):
            out.held_back += 1
            continue
        n += 1
        item = Item(n=n, id=sid, source=source_of.get(sid) or "", line=_one_line(words, bank))
        out.items.append(item)
        clusters.setdefault(stratum[sid], []).append(item)
    for key in sorted(clusters, key=lambda k: (-sizes[k], k)):
        members = clusters[key]
        out.clusters.append((_cluster_summary(members, labels, sizes[key]), [m.n for m in members]))
    return out


# --------------------------------------------------------------------------- looks as contact sheets

_DIGITS = {
    "0": ("111", "101", "101", "101", "111"), "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"), "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"), "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"), "7": ("111", "001", "001", "001", "001"),
    "8": ("111", "101", "111", "101", "111"), "9": ("111", "101", "111", "001", "111"),
}


def _stamp_number(canvas: np.ndarray, x0: int, y0: int, number: int, scale: int = 4) -> None:
    text = str(number)
    w = (len(text) * 4 + 1) * scale
    h = 7 * scale
    canvas[y0:y0 + h, x0:x0 + w] = 255
    for k, ch in enumerate(text):
        for r, row in enumerate(_DIGITS[ch]):
            for c, bit in enumerate(row):
                if bit == "1":
                    y, x = y0 + (1 + r) * scale, x0 + (1 + k * 4 + c) * scale
                    canvas[y:y + scale, x:x + scale] = 0


def _png(rgb: np.ndarray) -> bytes:
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(tag + body) & 0xFFFFFFFF
        return len(body).to_bytes(4, "big") + tag + body + crc.to_bytes(4, "big")

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0]))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def contact_sheet(pictures: list[bytes]) -> tuple[str, bytes] | None:
    """One contact sheet of up to :data:`SHEET_CELLS` pictures: numbered cells (1…), :data:`SHEET_COLS` across, each
    picture fitted in its cell, ≤ :data:`SHEET_SIDE` wide, as a JPEG (a PNG where it cannot be shrunk). None when no
    picture could be read. The pictures are only ever the person's Looks (the ruling of 2026-12-05)."""
    from api.services import image_decode

    cells = pictures[:SHEET_CELLS]
    rows = (len(cells) + SHEET_COLS - 1) // SHEET_COLS
    canvas = np.full((max(1, rows) * CELL, SHEET_COLS * CELL, 3), 236, dtype=np.uint8)
    drawn = 0
    for i, data in enumerate(cells):
        try:
            px = image_decode.decode(data, max_side=CELL - 4)
        except Exception:  # noqa: BLE001 — a look whose picture cannot be read leaves its cell grey
            continue
        h, w = px.shape[:2]
        y0, x0 = (i // SHEET_COLS) * CELL + (CELL - h) // 2, (i % SHEET_COLS) * CELL + (CELL - w) // 2
        canvas[y0:y0 + h, x0:x0 + w] = px[:, :, :3]
        drawn += 1
    for i in range(len(cells)):
        _stamp_number(canvas, (i % SHEET_COLS) * CELL + 2, (i // SHEET_COLS) * CELL + 2, i + 1)
    if not drawn:
        return None
    png = _png(canvas)
    small = image_decode.shrink_jpeg(png, SHEET_SIDE)
    return ("image/jpeg", small) if small else ("image/png", png)


@dataclass
class LookCell:
    ref_id: str
    title: str
    line: str
    picture: bytes | None = None


def looks_for(memory_path, *, pictures: bool, cap: int = SHEET_CELLS * MAX_SHEETS) -> list[LookCell]:
    """His looks, newest first, at most ``cap``: each with its words and, when ``pictures`` and it has one, its
    screenshot's bytes. A look whose words may be sensitive is left out."""
    bank = Path(memory_path).name
    out: list[LookCell] = []
    refs = sorted(design_refs.list_refs(memory_path), key=lambda r: r.captured or "", reverse=True)
    for ref in refs:
        if len(out) >= cap:
            break
        words = [ref.title, ref.site, ref.note if ref.note_by == design_refs.USER else ""]
        if _sensitive(" ".join(str(w or "") for w in words)):
            continue
        data = None
        if pictures:
            try:
                files = design_refs.picture_files(memory_path, ref)
                data = files[0][0].read_bytes() if files else None
            except OSError:
                data = None
        out.append(LookCell(ref.id, ref.title or "", _one_line(words, bank), data))
    return out


# --------------------------------------------------------------------------- the words prompt

SYSTEM = (
    "You help a person sort the things they saved (links, posts, videos, repositories, books, pictures) into groups of "
    "their own. Propose between {lo} and {hi} groups that together cover most of what is listed. A group is about "
    "WHAT the saved things ARE or are for, in the person's own plain words: a topic, a kind of thing or a use "
    "(for example \"Recipes\", \"Talks to watch\", \"Design references\", \"Tools I might use\"). Prefer the names of "
    "the person's own lists and folders when they fit.\n"
    "Rules:\n"
    "- Never make a group about people's bodies, appearance or looks, health, sexuality or ethnicity, however the saves "
    "read; leave such saves out of every group.\n"
    "- Names are one to four plain words. Each group has a one-line description a sorter can use to decide whether a "
    "new save belongs to it. Do not use a technique name from the list given, and do not propose a group called Other.\n"
    "- A group is read by its saves: put each listed save in at most one group, and leave a save out when no group "
    "fits it.\n"
    "Saves are listed under clusters of saves that look alike, each with a number such as s12. Looks (design "
    "references) are listed as L3 (and, when pictures come with them, numbered in the contact sheets in order).\n"
    "Answer with JSON only: {{\"groups\": [{{\"name\": \"...\", \"description\": \"...\", \"saves\": [\"s1\", \"L3\"]}}]}}."
)
WORDS_ONLY = "You cannot see the looks' pictures: read only their words."


def build_messages(sample_: Sample, looks: list[LookCell], techniques: list[str], *,
                   sheets: list[tuple[str, bytes]] | None = None) -> list[dict]:
    lines = [f"The person has {sample_.total} saves; here is a sample of {len(sample_.items)}, grouped by what they look like."]
    if techniques:
        lines.append("Technique names already in use (never a group's name): " + "; ".join(techniques))
    by = sample_.by_number()
    for summary, numbers in sample_.clusters:
        lines.append(f"\nCluster: {summary}")
        lines += [f"s{n}: {by[n].line}" for n in numbers if n in by]
    if looks:
        lines.append("\nLooks:")
        lines += [f"L{i}: {c.line}" for i, c in enumerate(looks, 1)]
    text = "\n".join(lines)
    system = SYSTEM.format(lo=6, hi=GROUPS_MAX) + ("" if sheets else (f"\n{WORDS_ONLY}" if looks else ""))
    if not sheets:
        return [{"role": "system", "content": system}, {"role": "user", "content": text}]
    parts: list[dict] = []
    for n, (media, data) in enumerate(sheets):
        first = n * SHEET_CELLS + 1
        parts.append({"type": "text", "text": f"Contact sheet {n + 1}: looks L{first} to L{first + SHEET_CELLS - 1}, "
                                              "numbered in each cell's corner."})
        parts.append({"type": "image_url", "image_url": {"url": f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"}})
    parts.append({"type": "text", "text": text})
    return [{"role": "system", "content": system}, {"role": "user", "content": parts}]


# --------------------------------------------------------------------------- the answer


@dataclass
class Report:
    sampled: int = 0
    held_back: int = 0
    looks: int = 0
    groups: int = 0
    dropped: dict[str, int] = field(default_factory=dict)
    engine: str | None = None
    model: str | None = None
    basis: str = "words"
    reason: str | None = None

    def drop(self, why: str) -> None:
        self.dropped[why] = self.dropped.get(why, 0) + 1


def clean(raw: Any, sample_: Sample, looks: list[LookCell], memory_path, report: Report) -> list[dict]:
    """The groups as stored, from an engine's answer: names scrubbed and bounded; a group about people's bodies, looks,
    health, sexuality or ethnicity, one under an ingredient's name or an existing group's, a repeat or Other dropped
    (its saves wait for Other); each save in at most one group; at most :data:`GROUPS_MAX`."""
    bank = Path(memory_path).name
    groups = raw.get("groups") if isinstance(raw, dict) else None
    if not isinstance(groups, list):
        return []
    by = sample_.by_number()
    look_ids = {f"L{i}": c.ref_id for i, c in enumerate(looks, 1)}
    seen_names: set[str] = set()
    taken: set[str] = set()
    out: list[dict] = []
    for g in groups:
        if not isinstance(g, dict):
            continue
        name = " ".join(str(g.get("name") or "").split())
        description = " ".join(str(g.get("description") or "").split())
        name, n1 = episode_scrub.scrub(name)
        description, n2 = episode_scrub.scrub(description)
        episode_scrub.record("group_suggest", n1 + n2, bank=bank)
        name = name[:NAME_CHARS].strip(" .,;:-")
        description = description[:DESCRIPTION_CHARS].strip()
        key = design_refs.technique_key(name)
        if not key or len(name.split()) > NAME_WORDS:
            report.drop("name")
            continue
        if barred(name) or barred(description):
            report.drop("barred")
            continue
        if key in seen_names:
            report.drop("repeat")
            continue
        found = saved_groups.resolve(memory_path, name)
        if found is not None:
            report.drop("ingredient" if found["kind"] == "technique" else "taken")
            continue
        seen_names.add(key)
        members, looks_in = [], []
        for ref in g.get("saves") if isinstance(g.get("saves"), list) else []:
            tag = str(ref).strip()
            if tag in taken:
                continue
            if tag.startswith("L") and tag in look_ids:
                taken.add(tag)
                looks_in.append(look_ids[tag])
            elif tag[:1] == "s" and tag[1:].isdigit() and int(tag[1:]) in by:
                taken.add(tag)
                members.append(by[int(tag[1:])].id)
        if not members and not looks_in:
            report.drop("empty")
            continue
        out.append({"name": name, "description": description, "saves": members, "looks": looks_in})
    return out[:GROUPS_MAX]


def finish(groups: list[dict], sample_: Sample) -> list[dict]:
    """Each group's estimated count over every save (its share of the sample, scaled) and two examples from different
    sources where it can; the groups largest first. What is stored for the sheet."""
    out = []
    n = max(1, len(sample_.items))
    by_id = {i.id: i for i in sample_.items}
    for g in groups:
        ids = g["saves"]
        examples: list[str] = []
        used: set[str] = set()
        for sid in ids:
            src = by_id[sid].source if sid in by_id else ""
            if src not in used and len(examples) < 2:
                examples.append(sid)
                used.add(src)
        for sid in ids:
            if len(examples) < 2 and sid not in examples:
                examples.append(sid)
        est = int(round(len(ids) / n * sample_.total))
        out.append({"key": design_refs.technique_key(g["name"]), "name": g["name"], "description": g["description"],
                    "count": est, "examples": examples, "saves": ids, "looks": g["looks"]})
    out.sort(key=lambda g: (-g["count"], g["name"]))
    return out


# --------------------------------------------------------------------------- the engine step


def due(memory_path, state: dict, total: int, *, force: bool = False) -> str | None:
    """Why Sleep should look now, or None: ``asked`` (he asked, and nothing waits) or ``first`` (enough saves and no
    groups of his, never suggested before). A dismissal waits for him to ask again; a run that failed three times too."""
    if pending(memory_path) is not None:
        return None
    if int(state.get("fails") or 0) >= MAX_FAILS and not state.get("asked"):
        return None
    if state.get("asked") or force:
        return "asked" if total >= 1 else None
    if state.get("dismissed") or state.get("accepted") or state.get("suggestion"):
        return None
    if saved_groups.live_groups(memory_path):
        return None
    return "first" if total >= MIN_SAVES else None


async def run_tail(memory_path: Path, settings, *, user_triggered: bool, llm_fn: Callable[..., Any] | None = None,
                   engine: tuple[Any, str | None, str] | None = None, report: Report | None = None,
                   environ=os.environ) -> Report:
    """Make tonight's suggestion when it is due. Never raises. Nothing is sent when nothing is due; a plan limit leaves
    the run for the next night; the answer is kept outside the bank."""
    from api.services import demo_guard, design_reading, engine_errors, saved_items

    report = report if report is not None else Report()
    memory_path = Path(memory_path)
    if demo_guard.is_demo(memory_path):
        report.reason = "demo"
        return report
    try:
        state = load_state(memory_path)
        total = await asyncio.to_thread(lambda: len(saved_items._select(memory_path, saved_items.SavedFilter())["kept"]))
        why = due(memory_path, state, total)
        if why is None:
            report.reason = "nothing"
            return report
        if why == "asked" and total < 20:
            report.reason = "too_few_saves"
            return report
        resolved, label, reason = engine if engine is not None else await design_reading.engine_for(
            settings, user_triggered=user_triggered or why == "asked")
        report.engine = label
        if resolved is None:
            report.reason = reason
            return report
        sample_ = await asyncio.to_thread(build_sample, memory_path)
        report.sampled, report.held_back = len(sample_.items), sample_.held_back
        if len(sample_.items) < 12:
            report.reason = "too_few_saves"
            return report
        pictures = design_reading.pictures_allowed(environ) and design_reading.engine_sees_pictures(resolved)
        looks = await asyncio.to_thread(looks_for, memory_path, pictures=pictures)
        sheets: list[tuple[str, bytes]] = []
        if pictures and any(c.picture for c in looks):
            # Cells are the looks in order; a look with no picture leaves its cell grey.
            for start in range(0, min(len(looks), SHEET_CELLS * MAX_SHEETS), SHEET_CELLS):
                block = [c.picture or b"" for c in looks[start:start + SHEET_CELLS]]
                sheet = await asyncio.to_thread(contact_sheet, block)
                if sheet:
                    sheets.append(sheet)
        report.looks = len(looks)
        report.basis = "words+looks" if sheets else "words"
        names = await asyncio.to_thread(design_refs.technique_names, memory_path)
        messages = build_messages(sample_, looks, names, sheets=sheets or None)
        fn = llm_fn or _default_llm_fn(resolved)
        parsed, model = await _ask(settings, fn, messages, TIMEOUT_S)
        report.model = model
        groups = clean(parsed, sample_, looks, memory_path, report) if parsed else []
        if len(groups) < GROUPS_MIN:
            report.reason = "too_few_groups"
            raise _Failed
        groups = finish(groups, sample_)
        report.groups = len(groups)
        sid = f"gs-{secrets.token_hex(4)}"
        state = load_state(memory_path)
        state.update({"suggestion": {"id": sid, "status": PENDING, "made": _now(), "basis": report.basis,
                                     "sampled": len(sample_.items), "total": sample_.total, "groups": groups},
                      "asked": False, "fails": 0})
        await asyncio.to_thread(save_state, memory_path, state)
    except _Failed:
        await asyncio.to_thread(_note_failure, memory_path)
    except (engine_errors.EngineThrottled, engine_errors.EngineExhausted, engine_errors.EngineOverage):
        report.reason = "plan_limit"   # a pause: the next run tries again, and it is not a failure
    except Exception as exc:  # noqa: BLE001 — never raises into the cycle
        logger.info(f"group suggest failed ({type(exc).__name__})")
        report.reason = report.reason or "engine_error"
        await asyncio.to_thread(_note_failure, memory_path)
    return report


class _Failed(Exception):
    pass


def _default_llm_fn(resolved):
    from api.services import providers

    return providers.resolve_llm_fn(resolved, stage=STAGE, is_async=False)


def _note_failure(memory_path) -> None:
    state = load_state(memory_path)
    state["fails"] = int(state.get("fails") or 0) + 1
    save_state(memory_path, state)


async def _ask(settings, fn, messages, timeout: int) -> tuple[dict | None, str | None]:
    """One call: ``(answer or None, the model that answered)``; a plan limit raises."""
    from api.services import design_reading, engine_identity, json_parse, web_lookup

    resp = await asyncio.to_thread(fn, messages=messages, timeout=timeout)
    model = web_lookup._model_of(resp)
    try:
        parsed = json_parse.parse_json_object(web_lookup._content(resp))
    except Exception:  # noqa: BLE001 — an answer that is not JSON makes no suggestion
        return None, model
    plan_ids = await engine_identity.aidentities(settings)
    if plan_ids and engine_identity.leaks(parsed, design_reading._text_of(messages), plan_ids):
        return None, model
    return parsed, model


# --------------------------------------------------------------------------- what the app is served


def wire(memory_path) -> dict:
    """The sheet's body: ``{"suggestion": {id, made, basis, total, groups: [{key, name, description, count, examples:
    [{id, title}]}]} | null, "asked": bool}``. Example titles are read from his own saves, never sent anywhere."""
    state = load_state(memory_path)
    sug = pending(memory_path)
    if sug is None:
        return {"suggestion": None, "asked": bool(state.get("asked"))}
    titles = _titles(memory_path, {sid for g in sug.get("groups") or [] for sid in g.get("examples") or []})
    groups = [{"key": g.get("key"), "name": g.get("name"), "description": g.get("description") or "",
               "count": int(g.get("count") or 0),
               "examples": [{"id": sid, "title": titles.get(sid) or ""} for sid in g.get("examples") or []]}
              for g in sug.get("groups") or []]
    return {"suggestion": {"id": sug["id"], "made": sug.get("made"), "basis": sug.get("basis"),
                           "total": int(sug.get("total") or 0), "groups": groups},
            "asked": bool(state.get("asked"))}


def _titles(memory_path, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    from api.services import saved_items

    try:
        sel = saved_items._select(Path(memory_path), saved_items.SavedFilter())
    except Exception:  # noqa: BLE001
        return {}
    return {r["id"]: str(r.get("title") or "") for r in sel["kept"] if r["id"] in ids}


def as_inbox_item(memory_path) -> dict | None:
    """The one inbox card while a suggestion waits (``InboxItem`` fields), or None. Priority below an agent's request."""
    sug = pending(memory_path)
    if sug is None:
        return None
    n = len(sug.get("groups") or [])
    word = "group" if n == 1 else "groups"
    return {"id": f"groupsuggest-{sug['id']}", "kind": KIND, "required_input": "choice", "status": "pending",
            "priority": 0.9, "title": f"Sleep found {n} {word}",
            "body": "Groups for what you saved, in your words. Nothing is sorted until you make them yours.",
            "question": f"Sleep found {n} {word} in what you saved.",
            "options": [{"key": "look", "label": "Look at them"}, {"key": "dismiss", "label": "Not now"}],
            "created_date": str(sug.get("made") or "")[:10], "allow_other": False, "allow_defer": False}


KIND = "group_suggestion"
PREFIX = "groupsuggest-"


def is_item_id(item_id: str) -> bool:
    return str(item_id or "").startswith(PREFIX)
