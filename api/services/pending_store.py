"""The pending store — names Sleep heard once and has not promoted, and what it
heard about them before they had a page (G141 PJ-0b).

``<bank>/pending_entities.jsonl``, one JSON object per line. Stage 2 parks every
sub-threshold entity here (the promotion model's first rung, CLAUDE.md "Entity
promotion") and promotes it on its next mention (``entity_resolver.resolve``);
G102's link recon parks a first mention the same way. The file used to be read
and written inside ``vector_index.SqliteVecIndexer``. It moved here (R-HP1)
because PJ-0b's hold and release are file work with no embedding — Stage 5.56
must not build a vector index to keep a claim. ``SqliteVecIndexer`` keeps its
embedding of these lines and delegates the file to this module: ONE writer.

Not a derived artifact (TODO ruling 3): deleting it costs facts — a first
mention and, since PJ-0b, the claims Sleep heard about that name. So it stays
where it always was, tracked in the bank's git and committed by the cycle that
changed it.

**The hold.** A line may carry ``held_claims``: the Stage-1 claims whose subject
is this name's slug, each as ``Claim.to_dict()`` — its id, observer, trust,
context, validity and G118 evidence spans (offsets and a hash into the source
episode, never a copy of its text). Omitted when empty, so every line written
before PJ-0b loads and saves byte for byte. A line that holds claims leaves the
store ONLY through :func:`release`, called after Stage 5.56 wrote them onto the
page (R-HP4): :func:`take` (promotion) keeps it, :func:`upsert` (a re-park)
carries its hold, and nothing expires a line (R-HP9). The one other way its claims
leave: the person's inbox answer that the name IS a page (G209) lands them there
(:func:`answered`) and only then takes exactly those off (:func:`drop_released`).
"""

from __future__ import annotations

import json
import os
import pickle
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

from loguru import logger

from api.services.claims import Claim
from api.services.id_utils import bank_file, sanitize_id

PENDING_STORE_FILE = "pending_entities.jsonl"

#: R-HP3 — claims held per name, head-stable. A name promotes on its next
#: conversation (`promotion`), so a held name normally carries a handful; only
#: a name Stage 2 keeps re-parking (an ``unsure`` match, or one conversation
#: read again and again) comes near this. Past it a claim is
#: refused at the door and counted — a claim already held is never evicted.
MAX_HELD_CLAIMS = 50

#: R-HP11 — every read-modify-write below runs under this lock. Stage 2's
#: flush, Stage 5.56 and link recon all write this file; today each does so
#: synchronously on the event loop, and the lock keeps a lost update
#: impossible if one of them moves to a worker thread (`asyncio.to_thread`).
_LOCK = threading.Lock()


@dataclass
class PendingEntity:
    """A sub-threshold entity (first mention) awaiting a promotion trigger."""

    name: str
    type: str
    description: str
    source_episode: str
    confidence: float
    tags: list[str]
    history_entries: list[dict]
    # G141 PJ-0b (R-HP1): what Sleep heard about this name while it had no
    # page, as `Claim.to_dict()` — spans into the episode, never its text.
    held_claims: list[dict] = field(default_factory=list)
    # What the page would have said (page quality, 2026-10-09): a name below the
    # promotion bar used to keep only its description, tags and history, so the
    # summary and facts of its first conversation were gone by the time a second
    # one promoted it. The extraction's own text, never the conversation's; its
    # G118 item records (reasoning rows: an episode id and a body hash) ride along.
    summary: str = ""
    key_facts: list[str] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    item_inputs: list[dict] = field(default_factory=list)
    # Every conversation that named it, as {episode, timestamp, day}: promotion
    # credits each one on the page, and "2+ conversations" counts them.
    heard_in: list[dict] = field(default_factory=list)
    # G179: a message conversation's correspondent waiting below the promotion bar — ``{name, kind}``. Its line is
    # keyed by the id its page will get (`correspondents.free_id`), never by its plain name, and found by this mark.
    correspondent: dict = field(default_factory=dict)
    # G209 (2026-10-27): the existing page this name was held AGAINST — a page bears its name (and its slug) but Stage 2
    # did not decide it is that page. Its held claims are released onto that page only on Stage 2's own verdict.
    held_against: str = ""
    # G227 (2026-10-29, #546 review): the person said THIS held mention is none of these pages ("Another one", or
    # "No, different") — ``{"pages": [ids], "episodes": [the conversations the line held when they answered]}``. Scoped
    # to the mention, never to the name: a later conversation naming one of those pages still joins it; only a re-read
    # of these conversations is kept apart, and the line's claims never follow the name onto one of these pages.
    apart: dict = field(default_factory=dict)
    # 2026-11-23 (`same_name_people`): two people known only by one first name are two lines, and the second is keyed by
    # the id its page will get (``marc-2``, never the plain name). ``title`` is the name that page will carry ("Marc");
    # a line of any other kind has none and is titled by its name.
    title: str = ""

    _OPTIONAL = ("summary", "key_facts", "links", "open_questions", "aliases", "item_inputs", "heard_in",
                 "correspondent", "held_against", "apart", "title")

    def to_dict(self) -> dict:
        data = {
            "name": self.name,
            "type": self.type,
            "description": self.description,
            "source_episode": self.source_episode,
            "confidence": self.confidence,
            "tags": self.tags or [],
            "history_entries": self.history_entries or [],
        }
        # Absent when empty: a line from before PJ-0b re-writes byte for byte.
        if self.held_claims:
            data["held_claims"] = list(self.held_claims)
        for key in self._OPTIONAL:  # absent when empty, the same way
            value = getattr(self, key)
            if value:
                data[key] = value
        return data

    def episodes(self) -> list[str]:
        """Every conversation this line heard the name in, the line's own first."""
        out = [self.source_episode] if self.source_episode else []
        for record in self.heard_in:
            episode = str(record.get("episode") or "") if isinstance(record, dict) else ""
            if episode and episode not in out:
                out.append(episode)
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "PendingEntity":
        def strings(key):
            return [str(v) for v in (data.get(key) or []) if isinstance(v, str) and v.strip()]

        def dicts(key):
            return [d for d in (data.get(key) or []) if isinstance(d, dict)]

        return cls(
            name=data.get("name", ""),
            type=data.get("type", "concept"),
            description=data.get("description", ""),
            source_episode=data.get("source_episode", ""),
            confidence=float(data.get("confidence", 0.3)),
            tags=data.get("tags", []) or [],
            history_entries=data.get("history_entries", []) or [],
            held_claims=[
                d for d in (data.get("held_claims") or []) if isinstance(d, dict) and d.get("id")
            ],
            summary=str(data.get("summary") or ""),
            key_facts=strings("key_facts"),
            links=[d for d in dicts("links") if d.get("url")],
            open_questions=strings("open_questions"),
            aliases=strings("aliases"),
            item_inputs=[d for d in dicts("item_inputs") if d.get("text") and isinstance(d.get("evidence"), list)],
            heard_in=[d for d in dicts("heard_in") if d.get("episode")],
            correspondent=data.get("correspondent") if isinstance(data.get("correspondent"), dict) else {},
            held_against=str(data.get("held_against") or ""),
            apart=_apart(data.get("apart")),
            title=str(data.get("title") or ""),
        )

    def apart_pages(self) -> set[str]:
        """The pages the person said this held mention is not (G227)."""
        return set((self.apart or {}).get("pages") or ())

    def apart_episodes(self) -> set[str]:
        """The conversations that answer covered — a re-read of one of them is the same mention."""
        return set((self.apart or {}).get("episodes") or ())


def _apart(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    pages = [str(p) for p in raw.get("pages") or [] if isinstance(p, str) and p.strip()]
    episodes = [str(e) for e in raw.get("episodes") or [] if isinstance(e, str) and e.strip()]
    return {"pages": pages, "episodes": episodes} if pages else {}


def _labels(line: PendingEntity) -> list[str]:
    """A held name and its aliases: what a save's reason must name to make the held line his (`saves_bounded.Saves.of`)."""
    return [t for t in (line.name, *(line.aliases or ())) if str(t or "").strip()]


def _texts(*lists) -> list[str]:
    out, seen = [], set()
    for values in lists:
        for value in values or []:
            key = " ".join(str(value).split()).lower()
            if key and key not in seen:
                seen.add(key)
                out.append(value)
    return out


def _carry(prior: PendingEntity, entity: PendingEntity) -> None:
    """A re-park keeps what the replaced line heard (page quality, 2026-10-09).

    Stage 2 re-parks a name when the same conversation is read again (a resumed
    one) or its match was ``unsure``: the fresh line knows only this read, and
    replacing the old one dropped the first read's facts. Lists are unions (the
    old line's items first, a fact the old line already says folded away), the
    newer summary and description win as before — the old ones stay as facts
    when they say something the line does not — and every conversation either
    line heard is kept."""
    from api.services import fact_policy

    displaced = [t for t in (prior.summary, prior.description)
                 if t and t not in (entity.summary, entity.description)]
    entity.summary = entity.summary or prior.summary
    entity.description = entity.description or prior.description
    said = fact_policy.sentences(entity.summary or entity.description)
    names = [entity.name, *(entity.aliases or []), *(prior.aliases or [])]
    displaced = [s for t in displaced for s in fact_policy.standalone(t, names) if not fact_policy.covered(s, said)]
    facts, _ = fact_policy.union(list(prior.key_facts), _texts(entity.key_facts, displaced), extend_existing=True)
    entity.key_facts = _texts(facts)
    links, urls = [], set()
    for link in list(prior.links) + list(entity.links):
        if link.get("url") not in urls:
            urls.add(link.get("url"))
            links.append(link)
    entity.links = links
    entity.open_questions = _texts(prior.open_questions, entity.open_questions)
    entity.aliases = _texts(prior.aliases, entity.aliases)
    entity.tags = sorted(set(prior.tags or []) | set(entity.tags or []))
    history = list(prior.history_entries or [])
    for item in entity.history_entries or []:
        if item not in history:
            history.append(item)
    entity.history_entries = history
    inputs = list(prior.item_inputs)
    for record in entity.item_inputs:
        if record not in inputs:
            inputs.append(record)
    entity.item_inputs = inputs
    heard = {r["episode"]: r for r in prior.heard_in if r.get("episode")}
    if prior.source_episode and prior.source_episode not in heard:
        heard[prior.source_episode] = {"episode": prior.source_episode}
    for record in entity.heard_in:
        heard.setdefault(record["episode"], record)
    if entity.source_episode and entity.source_episode not in heard:
        heard[entity.source_episode] = {"episode": entity.source_episode}
    entity.heard_in = list(heard.values())
    entity.source_episode = prior.source_episode or entity.source_episode
    entity.confidence = max(float(prior.confidence or 0), float(entity.confidence or 0))
    entity.correspondent = entity.correspondent or prior.correspondent
    entity.title = entity.title or prior.title
    if prior.apart:   # the person's answer about this mention outlives a re-park (G227)
        entity.apart = _apart({"pages": [*prior.apart_pages(), *entity.apart_pages()],
                               "episodes": [*prior.apart_episodes(), *entity.apart_episodes()]})


class HoldOutcome(NamedTuple):
    """Of the claims offered for one subject: how many are now held (new, or
    merged into a claim already held under the same id) and how many the
    per-name cap refused (R-HP3)."""

    held: int
    capped: int


@dataclass
class Release:
    """One pending line whose claims can go onto a page now (R-HP5): ``name`` is
    the line's key, ``target`` the page id, ``claims`` re-keyed onto it."""

    name: str
    target: str
    claims: list[Claim]


def store_path(memory_path: Path) -> Path:
    return Path(memory_path) / PENDING_STORE_FILE


#: ``load``'s last read: (store path, (mtime_ns, size, inode), the lines pickled). A Sleep batch loads the store several
#: times (release, hold, the waiting count; ~0.9 s each on the owner's 7,000-line store, 2026-12-07); unchanged since,
#: a load is one unpickle. Each caller still gets its own lines to change. ``save`` replaces the file: a new stamp.
_LOADED: tuple[str, tuple[int, int, int], bytes] | None = None


def load(memory_path: Path) -> list[PendingEntity]:
    """Every line, in file order. A line that is not JSON is skipped, as
    ``SqliteVecIndexer._load_pending`` always did."""
    global _LOADED
    path = store_path(memory_path)
    try:
        st = path.stat()
    except OSError:
        return []
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    cached = _LOADED
    if cached is not None and cached[0] == str(path) and cached[1] == stamp:
        return pickle.loads(cached[2])
    out: list[PendingEntity] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(PendingEntity.from_dict(json.loads(line)))
        except Exception:
            continue
    try:
        st = path.stat()
        if (st.st_mtime_ns, st.st_size, st.st_ino) == stamp:   # unchanged while read: kept
            _LOADED = (str(path), stamp, pickle.dumps(out, protocol=pickle.HIGHEST_PROTOCOL))
    except (OSError, pickle.PicklingError, TypeError, AttributeError):
        pass
    return out


#: ``held_line``'s and ``apart_of``'s one index: (store path, (mtime_ns, size, inode), first line's text by lower-cased name,
#: the pages said apart by lower-cased name). Text, never parsed lines: a large store stays a few untracked strings for
#: the collector, and each hit parses a fresh ``PendingEntity`` its caller may change. ``save`` replaces the file, so
#: every write gets a new inode and the next read sees it.
_INDEX: tuple[str, tuple[int, int, int], dict[str, str], dict[str, frozenset[str]]] | None = None


def _index(memory_path: Path) -> tuple[dict[str, str], dict[str, frozenset[str]]]:
    """The store's lookups, read once per change of the file (the stall of 2026-11-05: Stage 2 asked by name thousands
    of times a batch, and each ask parsed every line)."""
    global _INDEX
    path = store_path(memory_path)
    try:
        st = path.stat()
    except OSError:
        return {}, {}
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    cached = _INDEX
    if cached is not None and cached[0] == str(path) and cached[1] == stamp:
        return cached[2], cached[3]
    by_name: dict[str, str] = {}
    apart: dict[str, set[str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            entry = PendingEntity.from_dict(json.loads(raw))
        except Exception:
            continue
        key = entry.name.lower()
        by_name.setdefault(key, raw)
        if entry.apart_pages():
            apart.setdefault(key, set()).update(entry.apart_pages())
    frozen = {key: frozenset(pages) for key, pages in apart.items()}
    _INDEX = (str(path), stamp, by_name, frozen)
    return by_name, frozen


def held_line(memory_path: Path, name: str) -> PendingEntity | None:
    """The first line held under ``name`` (any case), as ``load`` would find it, without parsing the others."""
    raw = _index(memory_path)[0].get((name or "").lower())
    return PendingEntity.from_dict(json.loads(raw)) if raw is not None else None


def apart_of(memory_path: Path, name: str) -> frozenset[str]:
    """The pages the person said a mention held under ``name`` is not, over every line of that name (G227)."""
    return _index(memory_path)[1].get((name or "").strip().lower(), frozenset())


#: ``waiting_ids``' cache: store path -> ((mtime_ns, size), the ids). An inbox read asks it once per question.
_IDS_CACHE: dict[str, tuple[tuple[int, int], frozenset[str]]] = {}


def waiting_ids(memory_path: Path) -> frozenset[str]:
    """The page ids the parked names would get (``sanitize_id(line.name)``): a name below the promotion bar is still
    in memory, so a question about it is live (G209). Read once per change of the file."""
    path = store_path(memory_path)
    try:
        st = path.stat()
    except OSError:
        return frozenset()
    stamp = (st.st_mtime_ns, st.st_size)
    cached = _IDS_CACHE.get(str(path))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    ids = frozenset(sanitize_id(e.name) for e in load(memory_path) if e.name)
    _IDS_CACHE[str(path)] = (stamp, ids)
    return ids


def save(memory_path: Path, entries: list[PendingEntity]) -> None:
    """Replace the file with ``entries`` — atomically (R-HP11).

    The file now carries claims, and :func:`load` skips a line it cannot
    parse: a write torn by a killed process would be read back short and saved
    short by the next writer, losing held claims with nothing to count. So the
    text goes to a temp file in the bank directory and replaces the old file in
    one ``os.replace``. A failed write removes the temp file — a stray file in
    the bank would ride the next ``git add -A`` commit — and re-raises."""
    path = store_path(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(json.dumps(e.to_dict()) for e in entries) + "\n" if entries else ""
    from api.services import settle_guard

    settle_guard.writing(path)   # inside a Sleep settle: what the file holds now is its picture (a no-op anywhere else)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".pending_entities-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
        settle_guard.wrote(path, text.encode("utf-8"))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _merge_into(prior: dict, incoming: dict) -> bool:
    """A claim heard again under the same id adds its evidence and episodes —
    G118 R8's rule for a restatement (``claim_reconciler._reinforce``) and
    ``entities_to_claims``'s for overlapping chunks; everything else stays as
    first heard. True when ``prior`` changed."""
    changed = False
    for key in ("evidence", "source_episodes"):
        have = list(prior.get(key) or [])
        for item in incoming.get(key) or []:
            if item not in have:
                have.append(item)
                changed = True
        if have:
            prior[key] = have
    return changed


def _merged(first: list[dict], second: list[dict]) -> list[dict]:
    """Two holds as one, by claim id: ``first`` in order, then what ``second`` adds."""
    out = [dict(d) for d in first]
    by_id = {d.get("id"): d for d in out}
    for data in second:
        prior = by_id.get(data.get("id"))
        if prior is None:
            copy = dict(data)
            out.append(copy)
            by_id[copy.get("id")] = copy
        else:
            _merge_into(prior, data)
    return out


def upsert(memory_path: Path, entity: PendingEntity) -> None:
    """Park ``entity``: append it, or replace the same-named line(s), case-insensitive.

    G141 PJ-0b (R-HP4): the replaced line's hold is CARRIED onto the new one,
    never dropped. Stage 2 re-parks a name it could not settle — an ``unsure``
    match reaches the else-branch every cycle it is heard
    (``entity_resolver.resolve``) — with a fresh ``PendingEntity`` that knows
    nothing of what was held."""
    with _LOCK:
        entries = load(memory_path)
        key = entity.name.lower()
        carried: list[dict] = []
        kept: list[PendingEntity] = []
        for e in entries:
            if e.name.lower() == key:
                carried = _merged(carried, e.held_claims)
                _carry(e, entity)
            else:
                kept.append(e)
        entity.held_claims = _merged(carried, entity.held_claims)
        kept.append(entity)
        save(memory_path, kept)


def carry_in(memory_path: Path, lines: list[PendingEntity]) -> int:
    """Another home's held names (a reviewed bring-in, ruling 109), what they cite already re-pointed: a name held
    here too is heard again (:func:`upsert`), any other is added. One write for the new ones. How many came."""
    known = {e.name.strip().lower() for e in load(memory_path)}
    new = [e for e in lines if e.name.strip().lower() not in known]
    if new:
        save(memory_path, [*load(memory_path), *new])
    for entity in lines:
        if entity.name.strip().lower() in known:
            upsert(memory_path, entity)
    return len(lines)


def take(memory_path: Path, name: str) -> tuple[PendingEntity | None, bool]:
    """Promotion's read-and-remove: ``(line, removed)`` for the first line named
    ``name`` (case-insensitive); ``(None, False)`` when there is none.

    G141 PJ-0b (R-HP4): a line that holds claims is returned but NOT removed.
    Stage 2 flushes this at the end of ``resolve``, before Sleep's last three
    cancel points and before any page exists; the line leaves through
    :func:`release` once Stage 5.56 has written its claims onto the page — so
    a cancel, a failed Stage 5 or a failed claim write between the two leaves
    the claims where they were."""
    with _LOCK:
        entries = load(memory_path)
        key = (name or "").lower()
        for i, e in enumerate(entries):
            if e.name.lower() != key:
                continue
            if e.held_claims:
                return e, False
            del entries[i]
            save(memory_path, entries)
            return e, True
        return None, False


def amend_held(memory_path: Path, claim_ids: Iterable[str], change: Callable[[dict], bool]) -> int:
    """``change`` edits the stored dict of each held claim named, in place, and says whether it did (`replaced_relations`,
    G289: a held fact the person said was replaced is closed where it waits, and reopened by the Undo). One read, and one
    write only when one changed. Returns how many changed."""
    wanted = set(claim_ids)
    if not wanted:
        return 0
    with _LOCK:
        entries = load(memory_path)
        n = sum(1 for line in entries for data in line.held_claims if data.get("id") in wanted and change(data))
        if n:
            save(memory_path, entries)
        return n


def hold(
    memory_path: Path, offers: dict[str, list[Claim]], *, cap: int = MAX_HELD_CLAIMS,
) -> dict[str, HoldOutcome]:
    """Hold each subject's claims on the pending line whose slug IS that subject (R-HP2).

    ``sanitize_id(line.name)`` is the id Stage 2's promotion gives the page, so
    a held claim lands where the page will be; there is no fuzzy match over
    pending names. A claim already held under its id merges
    (:func:`_merge_into`); a new one is appended until the line holds ``cap``
    (head-stable, R-HP3). One read and at most one write for the whole cycle,
    and nothing is written when nothing changed — a bank with no store never
    gains one. Returns an outcome for every subject offered a non-empty list:
    ``(0, 0)`` for one with no line.

    G245 (ruling 80, Track 2c): a line every one of whose sources is a save with no words of the person's holds at most
    ``saves_bounded.MAX_HELD_CLAIMS`` claims (a name nobody talked about does not collect a post's worth of facts). What
    that limit refuses is in ``capped`` like any refusal (:func:`saves_refused` says how many were such)."""
    offers = {s: list(c) for s, c in offers.items() if c}
    if not offers:
        return {}
    from api.services import saves_bounded

    saves = saves_bounded.for_bank(memory_path)
    with _LOCK:
        entries = load(memory_path)
        by_slug: dict[str, PendingEntity] = {}
        for e in entries:
            by_slug.setdefault(sanitize_id(e.name), e)
        out: dict[str, HoldOutcome] = {}
        changed = False
        for subject, claims in offers.items():
            line = by_slug.get(subject)
            if line is None:
                out[subject] = HoldOutcome(0, 0)
                continue
            by_id = {d.get("id"): d for d in line.held_claims}
            held = capped = 0
            limit = cap
            if cap > saves_bounded.MAX_HELD_CLAIMS and saves.all_of(line.episodes(), _labels(line)):
                limit = saves_bounded.MAX_HELD_CLAIMS
            for claim in claims:
                data = claim.to_dict()
                prior = by_id.get(claim.id)
                if prior is not None:
                    changed = _merge_into(prior, data) or changed
                    held += 1
                elif len(line.held_claims) >= limit:
                    capped += 1
                else:
                    line.held_claims.append(data)
                    by_id[claim.id] = data
                    held += 1
                    changed = True
            out[subject] = HoldOutcome(held, capped)
        if changed:
            save(memory_path, entries)
        return out


def saves_refused(memory_path: Path, refused: dict[str, int]) -> int:
    """Of the claims :func:`hold` refused per subject (``{slug: how many}``), how many were refused by the limit on a
    line nothing but saves named (G245): the number a run reports as ``saves_held_capped``. Zero when no line is one."""
    refused = {s: n for s, n in refused.items() if n}
    if not refused:
        return 0
    from api.services import saves_bounded

    saves = saves_bounded.for_bank(memory_path)
    with _LOCK:
        lines = {sanitize_id(e.name): e for e in load(memory_path)}
    return sum(n for subject, n in refused.items()
               if subject in lines and saves.all_of(lines[subject].episodes(), _labels(lines[subject])))


def reanchor_held(memory_path: Path, move: Callable[[list[Claim]], int]) -> int:
    """G104 (#581's "left" list): the held claims' spans into a conversation edited since they were heard, moved onto
    its new body. ``move`` changes the claims' evidence (and, for words found in another conversation,
    `revision_support`, their ``source_episodes``) in place and returns how many it changed (`episode_revision.reanchor`).
    Only those two fields of a held dict are replaced, every other field kept byte for byte; one read, and one write
    only when one changed. Returns how many changed."""
    with _LOCK:
        entries = load(memory_path)
        moved = 0
        for line in entries:
            parsed: list[tuple[int, Claim]] = []
            for i, data in enumerate(line.held_claims):
                try:
                    parsed.append((i, Claim.from_dict(data)))
                except (TypeError, ValueError):
                    continue
            if not parsed:
                continue
            n = move([c for _, c in parsed])
            if n:
                for i, claim in parsed:
                    line.held_claims[i] = {**line.held_claims[i], "evidence": [e.to_dict() for e in claim.evidence],
                                           "source_episodes": list(claim.source_episodes or [])}
                moved += n
        if moved:
            save(memory_path, entries)
        return moved


def withdraw_episode(memory_path: Path, episode_id: str, gone: Callable[[PendingEntity], bool]) -> dict[str, int]:
    """G104 slice 3 (T3): ``episode_id`` was edited and ``gone(line)`` says a line's name is no longer in it. Each such
    line leaves that conversation: out of ``heard_in`` (and ``source_episode`` moves to the next one), its held claims
    only that conversation said go with it. A line it was the ONLY conversation of is removed whole, with its inputs and
    links. A name heard elsewhere keeps its description, summary and key facts — the extraction's text is not
    attributable per conversation. One read, one write only when something changed, under ``_LOCK``. Returns
    ``{"lines_removed", "episodes_left", "claims_dropped"}``."""
    counts = {"lines_removed": 0, "episodes_left": 0, "claims_dropped": 0}
    with _LOCK:
        entries = load(memory_path)
        kept: list[PendingEntity] = []
        for line in entries:
            if episode_id not in line.episodes() or not gone(line):
                kept.append(line)
                continue
            others = [e for e in line.episodes() if e != episode_id]
            if not others:
                counts["lines_removed"] += 1
                counts["claims_dropped"] += len(line.held_claims)
                continue
            line.heard_in = [r for r in line.heard_in if r.get("episode") != episode_id]
            if line.source_episode == episode_id:
                line.source_episode = others[0]
            before = len(line.held_claims)
            line.held_claims = [d for d in line.held_claims
                                if not (d.get("source_episodes") and set(d["source_episodes"]) <= {episode_id})]
            counts["episodes_left"] += 1
            counts["claims_dropped"] += before - len(line.held_claims)
            kept.append(line)
        if counts["lines_removed"] or counts["episodes_left"]:
            save(memory_path, kept)
    return counts


def drop_prose(memory_path: Path, episode_id: str, prior_hash: str, says_gone: Callable[[str], bool]) -> int:
    """G104 slice 3 (T6): the first read's PROSE a line holds for a name with no page — its ``summary``, ``description``,
    ``key_facts`` and ``history_entries`` — is what a page born from the line would be written from, so a conversation
    edited since must not seed it with words only the removed text said. ``says_gone(text)`` is the revision's own
    "says a removed word" test (`revision_prose`); ``prior_hash`` is the body hash of the version Sleep read.

    An item goes only when its input rows (``item_inputs``, the G118 reasoning rows) are ALL this conversation at that
    version and it says a removed word: a row citing another conversation, or another version, keeps it (independent
    support), and an item with no row is unattributable and stays. A history entry has no row of its own, so it goes only
    from a line whose every conversation is this one, and only when that line's rows rest on the version Sleep read.
    The dropped items' rows go with them; everything else, the held claims included, is untouched. One read, one write
    only when something left, under ``_LOCK``. Returns how many items left."""
    dropped = 0
    with _LOCK:
        entries = load(memory_path)
        for line in entries:
            if episode_id not in line.episodes():
                continue

            def mine(record: dict) -> bool:
                rows = [r for r in record.get("evidence") or [] if isinstance(r, dict)]
                return bool(rows) and all(r.get("episode") == episode_id and r.get("hash") == prior_hash for r in rows)

            def stale(record: dict) -> bool:
                return any(isinstance(r, dict) and r.get("episode") == episode_id and r.get("hash") != prior_hash
                           for r in record.get("evidence") or [])

            def goes(field_name: str, text: str) -> bool:
                records = [r for r in line.item_inputs
                           if r.get("field") == field_name and str(r.get("text") or "").strip() == text.strip()]
                return bool(text.strip()) and bool(records) and all(mine(r) for r in records) and says_gone(text)

            gone: list[tuple[str, str]] = []
            for field_name in ("summary", "description"):
                text = getattr(line, field_name)
                if goes(field_name, text):
                    gone.append((field_name, text))
                    setattr(line, field_name, "")
            kept_facts = []
            for fact in line.key_facts:
                if goes("key_facts", fact):
                    gone.append(("key_facts", fact))
                else:
                    kept_facts.append(fact)
            line.key_facts = kept_facts
            if (line.episodes() == [episode_id] and line.history_entries
                    and any(mine(r) for r in line.item_inputs) and not any(stale(r) for r in line.item_inputs)):
                kept_history = []
                for entry in line.history_entries:
                    event = str(entry.get("event") or "") if isinstance(entry, dict) else ""
                    if event and says_gone(event):
                        dropped += 1
                    else:
                        kept_history.append(entry)
                line.history_entries = kept_history
            if gone:
                texts = {(f, t.strip()) for f, t in gone}
                line.item_inputs = [r for r in line.item_inputs
                                    if (r.get("field"), str(r.get("text") or "").strip()) not in texts]
                dropped += len(gone)
        if dropped:
            save(memory_path, entries)
    return dropped


def drop_held(memory_path: Path, claim_ids: Iterable[str]) -> int:
    """G104 slice 3 (T3): take the claims ``claim_ids`` off every line that holds them — a conversation was edited and
    only its removed text said them, so they must never reach a page. Each line stays (what else it heard is still a
    first mention). One read, one write only when a claim left. Returns how many claims left."""
    ids = {str(i) for i in claim_ids if i}
    if not ids:
        return 0
    with _LOCK:
        entries = load(memory_path)
        gone = 0
        for e in entries:
            kept = [d for d in e.held_claims if d.get("id") not in ids]
            gone += len(e.held_claims) - len(kept)
            e.held_claims = kept
        if gone:
            save(memory_path, entries)
        return gone


def ready(memory_path: Path, target_of: Callable[[str, str], str],
          decided: Iterable[str] = ()) -> list[Release]:
    """Read-only: the holding lines whose claims can go onto a page NOW (R-HP5).

    ``target_of(line_name, subject)`` names the page — Stage 5.56 passes Stage
    2's exact verdict on the name this cycle, else the claims' own subject. A
    line whose target has no page is left for a later cycle. The claims come
    back re-keyed onto the target (R-CS1: a claim follows Stage 2's match),
    everything else as held. Nothing is removed here: that is :func:`release`,
    after the write succeeded (R-HP4). A held dict that no longer parses is
    skipped and counted in a warning — a count, never a name (R-CS3).

    G209 (2026-10-27): a line held AGAINST a page (``held_against``) is released onto that page only when its name is in
    ``decided`` (Stage 2 joined it there this cycle) — never because the page shares its name. A claim held on the
    line's behalf as its OBJECT (another page's claim about this name) keeps its subject and is re-pointed by object."""
    entities_dir = Path(memory_path) / "entities"
    decided_names = {str(n).lower() for n in decided or ()}
    out: list[Release] = []
    unreadable = 0
    for line in load(memory_path):
        claims: list[Claim] = []
        for data in line.held_claims:
            try:
                claims.append(Claim.from_dict(data))
            except (TypeError, ValueError):
                unreadable += 1
        if not claims:
            continue
        slug = sanitize_id(line.name)
        own = slug if any(slug in (c.subject, c.object) for c in claims) else claims[0].subject
        target = target_of(line.name, own) or own
        if line.held_against and target == line.held_against and line.name.lower() not in decided_names:
            continue
        if target in line.apart_pages():
            # G227: the person said this held mention is not that page; another mention of the name joining it this
            # cycle carries none of these claims there.
            continue
        page = bank_file(entities_dir, target)
        if page is None or not page.is_file():
            continue
        out.append(Release(line.name, target, _repoint(claims, slug, target)))
    if unreadable:
        logger.warning(f"pending store: {unreadable} held claim(s) could not be read; they leave with their line")
    return out


def repointed(subject: str, obj: str, slug: str, target: str) -> tuple[str, str]:
    """``(subject, object)`` of a claim of the line ``slug`` once it is re-keyed onto ``target`` (:func:`_repoint`'s one
    rule, also read by `revision_pairs` to know where a released claim went)."""
    if subject != slug and obj == slug:
        return subject, target
    return target, obj


def _repoint(claims: list[Claim], slug: str, target: str) -> list[Claim]:
    """A line's claims re-keyed onto ``target``: a claim held for this name as another page's OBJECT keeps its subject
    (that page keeps the claim) and points its object at ``target``; every other claim takes ``target`` as subject."""
    for claim in claims:
        claim.subject, claim.object = repointed(claim.subject, claim.object, slug, target)
    return claims


def replace_held(memory_path: Path, name: str, old_id: str,
                 stands: Callable[[Claim, list[Claim]], str | None]) -> str | None:
    """G104 (2026-11-25, `revision_pairs.apply_held`): take the held claim ``old_id`` off the ONE line named ``name``
    (case-insensitive) when ``stands(old, the line's other claims)`` names the claim of that same line that now stands in
    its place; the check runs under the lock on the line as it is now, after this pass's hold merged what it heard (a
    conversation read the same night that also says the old claim has added itself to its support by then). Every
    other line and claim is untouched, byte for byte; one write only when the claim left. Returns the id of the claim
    standing in its place, or ``None`` when nothing left."""
    key = (name or "").strip().lower()
    if not key or not old_id:
        return None
    with _LOCK:
        entries = load(memory_path)
        for e in entries:
            if e.name.lower() != key:
                continue
            parsed: list[tuple[int, Claim]] = []
            for i, data in enumerate(e.held_claims):
                try:
                    parsed.append((i, Claim.from_dict(data)))
                except (TypeError, ValueError):
                    continue
            old = next(((i, c) for i, c in parsed if c.id == old_id), None)
            if old is None:
                return None
            by = stands(old[1], [c for i, c in parsed if i != old[0]])
            if not by:
                return None
            del e.held_claims[old[0]]
            save(memory_path, entries)
            return by
        return None


def answered(memory_path: Path, name: str, target: str, *, subject_page: str = "") -> Release | None:
    """Read-only: the line named ``name`` (case-insensitive) re-keyed onto ``target`` — the page the PERSON said this
    name is (G209 held release, 2026-10-27: their inbox answer "same as <target>", through their own resolver). The
    same re-pointing as :func:`ready`; ``held_against`` is not consulted, because the person's answer is the verdict
    Stage 2 would otherwise wait for. ``None`` when no line holds claims under that name. Nothing is removed here:
    that is :func:`drop_released`, after the claims are on their pages.

    ``subject_page``: the page the question was asked about, when it was asked about a PAGE (a fold-page question, a
    page pair) rather than the held mention. A line Sleep held AGAINST that page is skipped: its claims were refused
    for that page, and an answer about the page says nothing about the mention."""
    key = (name or "").strip().lower()
    if not key or not target:
        return None
    for line in load(memory_path):
        if line.name.lower() != key or not line.held_claims:
            continue
        if subject_page and line.held_against == subject_page:
            return None
        claims: list[Claim] = []
        for data in line.held_claims:
            try:
                claims.append(Claim.from_dict(data))
            except (TypeError, ValueError):
                continue
        if not claims:
            return None
        return Release(line.name, target, _repoint(claims, sanitize_id(line.name), target))
    return None


def mark_apart(memory_path: Path, name: str, pages: Iterable[str], episodes: Iterable[str] = ()) -> bool:
    """G227 (#546 review): the person said the mention held under ``name`` is none of ``pages`` — recorded on ITS line,
    with the conversations it holds now (plus ``episodes``, the question's own), never as a name→page rejection. False
    when no line holds the name (nothing is recorded: a later mention is a new question)."""
    key = (name or "").strip().lower()
    pages = [str(p) for p in pages if str(p or "").strip()]
    if not key or not pages:
        return False
    entries = load(memory_path)
    for line in entries:
        if line.name.lower() != key:
            continue
        line.apart = _apart({"pages": [*line.apart_pages(), *pages],
                             "episodes": [*line.apart_episodes(), *line.episodes(), *episodes]})
        save(memory_path, entries)
        return True
    return False


def clear_apart(memory_path: Path, name: str, page: str) -> bool:
    """The person joined the mention held under ``name`` to ``page`` after all: their earlier "apart" no longer holds
    for that page (G227 — every join and split stays reversible). True when the store changed."""
    key = (name or "").strip().lower()
    entries = load(memory_path)
    for line in entries:
        if line.name.lower() == key and page in line.apart_pages():
            line.apart = _apart({"pages": sorted(line.apart_pages() - {page}),
                                 "episodes": sorted(line.apart_episodes())})
            save(memory_path, entries)
            return True
    return False


def held_against(memory_path: Path, name: str) -> str:
    """The page the line named ``name`` (case-insensitive) was held against, ``""`` for none."""
    key = (name or "").strip().lower()
    return next((line.held_against for line in load(memory_path) if key and line.name.lower() == key), "")


def drop_released(memory_path: Path, name: str, claim_ids: Iterable[str]) -> bool:
    """After an answered release wrote its claims: take those claims off the line named ``name``. The line itself stays
    (what else it heard is still a first mention; the resolver's :func:`take` retires a line with nothing held, as it
    always has). A claim that could not land (its page is gone) stays held. True when the store changed. A claim
    leaves the line at most once, so a later answer or Stage 2 finds nothing to release a second time."""
    key = (name or "").strip().lower()
    ids = {str(i) for i in claim_ids if i}
    if not key or not ids:
        return False
    with _LOCK:
        entries = load(memory_path)
        changed = False
        for e in entries:
            if e.name.lower() != key:
                continue
            left = [d for d in e.held_claims if d.get("id") not in ids]
            if len(left) != len(e.held_claims):
                e.held_claims = left
                changed = True
        if changed:
            save(memory_path, entries)
        return changed


def release(memory_path: Path, names: Iterable[str]) -> int:
    """Remove the lines whose claims Stage 5.56 just wrote onto their page — the
    one way a holding line leaves the store (R-HP4). Returns how many lines
    left; writes nothing when there is nothing to remove."""
    keys = {n.lower() for n in names if n}
    if not keys:
        return 0
    with _LOCK:
        entries = load(memory_path)
        kept = [e for e in entries if e.name.lower() not in keys]
        gone = len(entries) - len(kept)
        if gone:
            save(memory_path, kept)
        return gone


def unhold(memory_path: Path, subject: str, claim_id: str) -> bool:
    """Take ONE held claim back off the line whose slug is ``subject`` — the web lookup's undo, which withdraws only
    what its settle held (owner ruling 2026-10-16). The line itself stays. True when a claim left."""
    if not subject or not claim_id:
        return False
    with _LOCK:
        entries = load(memory_path)
        changed = False
        for e in entries:
            if sanitize_id(e.name) != subject:
                continue
            kept = [d for d in e.held_claims if d.get("id") != claim_id]
            if len(kept) != len(e.held_claims):
                e.held_claims = kept
                changed = True
        if changed:
            save(memory_path, entries)
        return changed


def waiting(memory_path: Path) -> tuple[int, int]:
    """``(claims, names)`` still held — R-HP12's ``claims_waiting``. A hold that
    never releases (its name was never mentioned again, or Stage 2 merged it
    into a page with another name and never heard it again) shows up here as a
    number instead of nowhere."""
    lines = [e for e in load(memory_path) if e.held_claims]
    return sum(len(e.held_claims) for e in lines), len(lines)
