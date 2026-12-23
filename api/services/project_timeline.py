"""G141 PJ-1 — where a project stands, derived from what every bank already holds ($0).

Pure, engine-free and thread-pool safe, like `provenance.entity_provenance`: it
reads markdown through `bank_index` and a per-request memo, writes nothing and
imports no engine. The caller passes the ACTIVE bank's path and the machine
zone (the split-brain rule; R-PJ7). Every date it serves is absolute — an ISO
day in that zone or a UTC instant — and nothing here reads today: "yesterday",
"overdue" and "quiet" are `project_state.timeline_state`'s, per viewer.

Layers (spec §6.1): the TREE (a project and its `part-of` sub-projects, depth
2, `project` pages only — R-PJB4); derived MOMENTS (claims sharing an anchor
episode and a local day, widened by span co-citation — R-PJB20); MILESTONES
(G17 `due` claims read as milestones — R-PJ4 read-compat, R-PJB21 — and stated
ends); legacy `## History` bullets; activity density; the Sleep queue's pending
conversations (R-PJB5); the CLUSTER around the project with the commons guard
(R-PJ20). PJ-3's EVENT claims (T5) are their own layer: happenings as rows and
open threads, `milestone` chains beside the read-compat dues, their
participants in the cluster. An event suppresses the moment of any episode it
cites, so a day never says the same thing twice — and an event claim never
becomes a moment's fact chip itself (it is already a row).
"""
from __future__ import annotations

import bisect
import json
import os
import sys
import re
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from api.models.schemas import (
    ActivityDay, ClusterGroup, ClusterMember, MilestoneRow, OpenThread, PendingConversations, ProjectCluster,
    ProjectDescriptionBy, ProjectKnowledge, ProjectNow, ProjectProgress, ProjectRef, ProjectRow, ProjectsResponse,
    ProjectTimeline, TimelineConversation,
    TimelineFact, TimelineItem, TimelineParticipant, TimelineQuote, TimelineWindow,
)
from api.services import (
    bank_index, claim_expiry, entity_body, episode_time, evidence, header_snapshot, inbox_context, project_birth,
    project_ownership,
    project_sections, project_state, search_index, session_stats, turn_authorship, when,
)
from api.services import private_store
from api.services.claim_reconciler import is_human
from api.services.claims import (
    HAPPENED, MILESTONE, Claim, Evidence, is_event, is_persons_words, is_record, is_value_predicate, parse_claims,
    strip_claims_block,
)
from api.services.hub_builder import _one_line_summary
from api.services.id_utils import sanitize_id
from api.services.transclusion_resolver import claim_to_model
from api.services import sensitive_titles

# Bumped when a payload gains a field a client must see (the graph.NODE_SHAPE rule); rides both ETags.
# g141-2 (T5): happenings, open threads and `milestone` chains join the payload.
# g141-3 (round 4 D6): an item carries at most PARTICIPANTS_SHOWN participants + `participantsTotal`,
# and a cluster group at most GROUP_CAP names no page holds yet.
# g141-4 (2026-10-19): a list row's `activity` is the window's first day only — the bar's start, the one thing the
# list draws from it; the detail keeps the series.
# g141-5 (2026-10-22, ruling 36 D4): a row says its `origin`; the detail adds `origin`, the six standard `sections` and
# `people`.
# g141-6 (2026-10-23): `lastRepoDay` — the newest day an agent session ran in the project's repository (the hook's own
# observation); its days count as activity in `momentDays`, and a moment needs the project discussed in substance.
# g141-7 (2026-10-27, ruling 45): a row and the detail say `mine` / `mineVia` and the person's `description` (+ who set
# it); the list adds `suggested` and `dismissed`; the detail adds `influences`, `conversationCount` and `knowledge`.
# g141-8 (2026-10-28, decisions 9 and 10): an open thread says `waitingOn`; the detail adds `conversationDays` (the
# pulse) and `pages` / `pagesTotal` / `pageCounts` (Pages in this project, tied by hand).
# g141-9 (G227, owner 2026-10-29): a "Pages in this project" row whose title another page shares adds `qualifier` and
# `displayName` (`same_name`).
# g141-10 (ruling 56, 2026-11-04): `GET /projects` carries only the person's own rows and `suggested` is always empty; a
# conversation row adds `by` and `reason`, the conversations read adds `proposed`, a page row adds `reason`.
# g141-11 (ruling 119, 2026-12-22): the timeline adds `calendars` (the ones the person ticked) and `events`.
# g141-12 (ruling 119, slice 4): `finishedOn` on a project, `last` on the list.
# g141-13 (ruling 119, slice 5): a page row's `group`, `origin`, `episodeId` and `folder`; the files of a tied folder.
PROJECT_SHAPE = "g141-13"
TREE_DEPTH = 2
MAX_SCAN_PAGES = 200          # §6.6: raw scans are capped; hitting the cap sets `partial`
COMMONS_DEGREE = 12           # R-PJ20
FACTS_SHOWN = 3               # §6.1: 3 facts, then "+N facts"
#: A conversation-day is a moment of the project only when the project is discussed there in substance (2026-10-23):
#: at least this many of its claims are about the project, or they are at least SUBSTANTIVE_SHARE of what was said.
SUBSTANTIVE_CLAIMS = 2
SUBSTANTIVE_SHARE = 1 / 4
GROUP_CAP = 8                 # §6.4
PARTICIPANTS_SHOWN = 12       # round 4 D6: a happening citing 622 papers beachballed the app (R4B-1)
ACTIVITY_DAYS = 120           # §10.1: ending at the last activity day, never "the last 120 days"
MAX_CONVERSATIONS = 20
MILESTONES_IN_ROW = 5
THREADS_IN_ROW = 3
GROUPS = (("People", ("person",)), ("Tools & infrastructure", ("tool", "directory")), ("Documents", ("media",)),
          ("Ideas", ("concept", "skill")), ("Sub-projects", ("project",)), ("Places & organisations", ("location", "company")))
_DUE_WORD = re.compile(r"\bdue\b", re.I)
_ISO_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_HISTORY_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s*[:\u2014–-]?\s*")
_NODE = ("", "node")

# Parsed claims per entity page, across requests, keyed on the `bank_index`
# stamp (mtime_ns, size) — the frontmatter cache's own rule, one level down.
# R-PJB9's bench: the pure-Python YAML constructor was ~40% of a project read
# even with the libyaml scanner. Stored as tuples and served as fresh lists;
# nothing in this module mutates a Claim, so sharing them is safe. Bounded:
# a bank switch or a mass rewrite simply refills it.
_CLAIMS_CACHE: dict[str, tuple[int, int, tuple[Claim, ...]]] = {}
_CLAIMS_CACHE_MAX = 8192
_CLAIMS_LOCK = threading.Lock()


def _cached_claims(f: bank_index.IndexedFile, body: Callable[[], str]) -> list[Claim]:
    key = str(f.path)
    with _CLAIMS_LOCK:
        hit = _CLAIMS_CACHE.get(key)
    if hit is not None and hit[0] == f.mtime_ns and hit[1] == f.size:
        return list(hit[2])
    claims = parse_claims(body())
    try:
        st = os.stat(f.path)
        unchanged = (st.st_mtime_ns, st.st_size) == (f.mtime_ns, f.size)
    except OSError:
        unchanged = False
    if unchanged:                      # never file a parse under a stamp it does not match
        with _CLAIMS_LOCK:
            if len(_CLAIMS_CACHE) >= _CLAIMS_CACHE_MAX:
                _CLAIMS_CACHE.clear()
            _CLAIMS_CACHE[key] = (f.mtime_ns, f.size, tuple(claims))
    return claims


# Per episode, across requests, keyed on its `bank_index` stamp: the start and stored time of every turn a span can
# land in (`evidence.turn_at`'s rule — a gap block is never a turn, a fragment resuming after a recorded gap belongs to
# the turn before it) and the recorded gaps. `_anchor` asked `turn_at` once per claim, re-reading the episode's whole
# `turns` sidecar through `with_turns` — whose 64-entry memo thrashes on a list that cites thousands of episodes:
# ~25k YAML parses, ~90 % of a 5 s `GET /projects` on an 8k-page synthetic bank (2026-10-19). Compact (offsets and
# instants only, never text) and bounded: a bank switch or a mass rewrite simply refills it.
_TurnTimes = tuple[tuple[int, ...], tuple[str | None, ...], tuple[tuple[int, int], ...]]
_TURN_TIMES: dict[str, tuple[int, int, _TurnTimes | None]] = {}
_TURN_TIMES_MAX = 50_000


def _turn_times(f: bank_index.IndexedFile, text: Callable[[], str | None]) -> _TurnTimes | None:
    """`(turn starts, their stored times, gap ranges)` of one episode, or `None` when it stores no `turns` sidecar."""
    key = str(f.path)
    hit = _TURN_TIMES.get(key)         # a dict read is atomic; only the fill below takes the lock
    if hit is not None and hit[0] == f.mtime_ns and hit[1] == f.size:
        return hit[2]
    value: _TurnTimes | None = None
    if f.has_turns:
        fm = bank_index.with_turns(f)
        stamps = evidence.turn_stamps(fm)
        if stamps:
            body = text() or ""
            gaps = evidence.gap_ranges(fm, body)
            spans = evidence.turns(body, stamps=stamps, gaps=gaps)
            starts: list[int] = []
            times: list[str | None] = []
            gap_ranges: list[tuple[int, int]] = []
            for i, t in enumerate(spans):
                if t.role == evidence.GAP_KIND:
                    gap_ranges.append((t.start, t.end))
                elif not (t.marker is None and i and spans[i - 1].role == evidence.GAP_KIND):
                    starts.append(t.start)
                    times.append(t.ts)
            value = (tuple(starts), tuple(times), tuple(gap_ranges))
    try:
        st = os.stat(f.path)
        unchanged = (st.st_mtime_ns, st.st_size) == (f.mtime_ns, f.size)
    except OSError:
        unchanged = False
    if unchanged:                      # never file a read under a stamp it does not match
        with _CLAIMS_LOCK:
            if len(_TURN_TIMES) >= _TURN_TIMES_MAX:
                _TURN_TIMES.clear()
            _TURN_TIMES[key] = (f.mtime_ns, f.size, value)
    return value


def _turn_times_of(bank: str) -> dict[str, tuple]:
    prefix = bank.rstrip(os.sep) + os.sep
    listed = bank_index.listing(Path(bank), "episodes")   # only a conversation the bank still holds, as read
    with _CLAIMS_LOCK:
        return {k: v for k, v in _TURN_TIMES.items()
                if k.startswith(prefix) and tuple(listed.get(os.path.basename(k)) or ()) == tuple(v[:2])}


def _seed_turn_times(bank: str, data: dict) -> None:
    """Back from `header_snapshot` after a restart. Safe as it stands: `_turn_times` uses an entry only at its stamp."""
    prefix = bank.rstrip(os.sep) + os.sep
    with _CLAIMS_LOCK:
        for k, v in data.items():
            if isinstance(k, str) and k.startswith(prefix) and isinstance(v, tuple) and len(v) == 3:
                _TURN_TIMES.setdefault(k, v)


# Speed 2026-12-04: kept across a restart (times and offsets only, never text).
header_snapshot.keep("project_timeline.turn_times", _turn_times_of, _seed_turn_times,
                     header_snapshot.code_mark(sys.modules[__name__], evidence))


def _turn_ts(times: _TurnTimes | None, start: int) -> str | None:
    """The stored time of the turn a span starting at `start` lands in — `evidence.turn_at(...)["ts"]`, by bisection."""
    if not times:
        return None
    starts, stamps, gaps = times
    if any(a <= start < b for a, b in gaps):
        return None
    i = bisect.bisect_right(starts, start) - 1
    return stamps[i] if i >= 0 else None


# `_Bank.resolve`'s lookup keys per reference string, across requests: `sanitize_id` was most of a resolve, and the
# list resolves every indexed claim's object (~43k on an 8k-page bank) on every read.
_REF_KEYS: dict[str, tuple[str, str, str]] = {}
_REF_KEYS_MAX = 60_000
# An FTS claim payload (its JSON, `search_index.claim_rows`) as the thin Claim `_payload_claim` makes, across
# requests: identical JSON is an identical claim, so the key is the text itself. Shared like `_CLAIMS_CACHE`'s.
# Least recently used first out: a claim edited away leaves its old JSON behind until it ages out. ~0.6 KB a claim
# beside its JSON key (shared with `claim_rows`), so the cap bounds it near 25 MB with keys; an 8k-page bank with 700
# projects holds ~13k (review of #354).
_PAYLOAD_CLAIMS: OrderedDict[str, "_PayloadClaim | None"] = OrderedDict()
_PAYLOAD_CLAIMS_MAX = 40_000


def _ref_keys(raw: str) -> tuple[str, str, str]:
    """`(stripped, lower-cased, sanitize_id)` of a reference — what `_Bank.resolve` looks up."""
    hit = _REF_KEYS.get(raw)
    if hit is None:
        ref = raw.strip()
        hit = (ref, ref.lower(), sanitize_id(ref) if ref else "")
        if len(_REF_KEYS) >= _REF_KEYS_MAX:
            _REF_KEYS.clear()
        _REF_KEYS[raw] = hit
    return hit


_EMPTY: dict = {}
_UNREAD = object()
_MISS = object()


def _day(value) -> str | None:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except (TypeError, ValueError):
        return None


def _open(c: Claim) -> bool:
    return c.valid_to is None and not c.superseded_by


@dataclass
class _EpisodeEpoch:
    """Per-claim and per-episode memos keyed on nothing but the episodes folder's state and the zone. A claim is keyed
    by ``id()``: ``held`` keeps every claim keyed alive for as long as the epoch lives, so no id is reused under it,
    and the epoch is dropped whole the moment an episode moves (a new conversation, a re-dated one, a deleted one)."""
    key: tuple
    ep_keys: dict = field(default_factory=dict)
    timed: dict = field(default_factory=dict)
    ep_days: dict = field(default_factory=dict)
    claim_convs: dict = field(default_factory=dict)
    anchor_days: dict = field(default_factory=dict)
    held: list = field(default_factory=list)
    ts_days: dict = field(default_factory=dict)
    ep_convs: dict = field(default_factory=dict)
    work_days: dict = field(default_factory=dict)      # `project_work`: an episode's days, last turns and time at work


#: bank -> its current `_EpisodeEpoch`. Bounded by what one bank's requests touch; past ``_EPOCH_HELD_MAX`` claims
#: held, a fresh epoch starts (a long-lived process whose pages keep changing never grows without bound).
_EPOCHS: dict[str, _EpisodeEpoch] = {}
_EPOCH_HELD_MAX = 200_000
_EPOCH_LOCK = threading.Lock()


def _episode_epoch(memory_path: Path, tz_name: str) -> _EpisodeEpoch:
    key = (tz_name, bank_index.dir_fingerprint(private_store.folder(Path(memory_path))))
    with _EPOCH_LOCK:
        epoch = _EPOCHS.get(str(memory_path))
        if epoch is None or epoch.key != key or len(epoch.held) > _EPOCH_HELD_MAX:
            epoch = _EPOCHS[str(memory_path)] = _EpisodeEpoch(key=key)
        return epoch


@dataclass
class _EntityEpoch:
    """The name index (``names``/``direct``) and every reference resolved through it (``resolved``, ``reverse``), keyed
    on the entities folder's fingerprint alone: a page renamed, aliased, added or removed moves it and drops the lot."""
    key: str
    names: dict | None = None
    direct: dict = field(default_factory=dict)
    resolved: dict = field(default_factory=dict)
    reverse: dict = field(default_factory=dict)


_ENTITY_EPOCHS: dict[str, _EntityEpoch] = {}


def _entity_epoch(memory_path: Path) -> _EntityEpoch:
    key = bank_index.dir_fingerprint(Path(memory_path) / "entities")
    with _EPOCH_LOCK:
        epoch = _ENTITY_EPOCHS.get(str(memory_path))
        if epoch is None or epoch.key != key:
            epoch = _ENTITY_EPOCHS[str(memory_path)] = _EntityEpoch(key=key)
        return epoch


class _Bank:
    """One request's view: frontmatter from `bank_index` (cached across
    requests), bodies and claims parsed at most once per request, and the raw-scan
    budget that sets `partial` (§6.6)."""

    def __init__(self, memory_path: Path, tz_name: str | None, transcript_exists=None):
        self.path = Path(memory_path)
        self.tz_name = tz_name or "UTC"
        self.tz = when.zone(tz_name)
        self.entities = {f.stem: f for f in bank_index.files(self.path, "entities")}
        self.episodes = {f.stem: f for f in bank_index.files(self.path, "episodes")}
        self._all: dict[str, list[Claim]] = {}
        self._beliefs: dict[str, list[Claim]] = {}
        self._bodies: dict[str, str] = {}
        self._texts: dict[str, str | None] = {}
        # A page's names and every reference resolved through them depend only on the pages' headers: they outlive
        # the request while the entities folder holds (`_entity_epoch`, speed 2026-10-29 — the list rebuilt the name
        # index of every page and re-resolved ~40k claim objects on every read of the owner's bank).
        names_epoch = _entity_epoch(self.path)
        self._names_epoch = names_epoch
        self._names: dict[str, str] | None = names_epoch.names
        self._sessions: dict[str, list[str]] | None = None
        self._owner: object = _MISS
        self._in_repos: list[tuple[str, dict]] | None = None
        self._parents: tuple[dict[str, str], dict[str, list[str]]] | None = None
        self._citing: dict[str, list[str]] = {}
        # What a claim's day and conversations are, and every episode fact they rest on, depends only on the episodes
        # folder and the zone: those memos outlive the request while both hold (`_episode_epoch`, speed 2026-10-29 —
        # the list re-derived ~10k claims' anchor days and conversations on every read).
        epoch = _episode_epoch(self.path, self.tz_name)
        self._ep_keys: dict[str, tuple] = epoch.ep_keys
        self._timed: dict[str, bool] = epoch.timed
        self._ep_days: dict[str, str | None] = epoch.ep_days
        self._claim_convs: dict[int, tuple[tuple[str, str], ...]] = epoch.claim_convs
        self._anchor_days: dict[int, str | None] = epoch.anchor_days
        self._held: list[Claim] = epoch.held
        self._ts_days: dict[str, str | None] = epoch.ts_days
        self._resolved: dict[str, str | None] = names_epoch.resolved
        self._stems: list[str] | None = None
        self._direct: dict[str, str] = names_epoch.direct
        self._reverse: dict[str, tuple[str | None, bool]] = names_epoch.reverse
        self._ep_convs: dict[str, tuple[tuple[str, str]] | None] = epoch.ep_convs
        self._work_days: dict[str, list[tuple[str, str, int]]] = epoch.work_days
        self._repo_sessions: list[tuple] | None = None
        self._current_remotes: dict[str, str] | None = None
        self._salt = _UNREAD
        self._grouped: dict[tuple[str, ...], list[str]] | None = None
        self.scanned = 0
        self.partial = False
        self.transcript_exists = transcript_exists or session_stats.default_transcript_exists
        # Round 4 C3: one join per request, sharing this request's episode bodies.
        self.turns = turn_authorship.TurnAuthorship(self.path, text=self.episode_text)

    def fm(self, eid: str) -> dict:
        f = self.entities.get(eid)
        return dict(f.frontmatter or {}) if f else {}

    def repo_sessions(self) -> list[tuple]:
        """``(family, folded repository names, local days, hashed remote or "", first, last instant)`` of every
        episode captured in a checkout the hook observed (``project_birth.observed_repo``), once per request: the days are the session's
        first and last turn, so a session resumed for days counts on the day it was last worked in. Frontmatter only —
        the backend never looks at the checkout itself (D2)."""
        if self._repo_sessions is None:
            out = []
            for f in self.episodes.values():
                fm = f.frontmatter or _EMPTY
                if "workspace_identity" not in fm:
                    continue
                repo = project_birth.observed_repo(fm)
                if repo is None:
                    continue
                days = []
                for key in ("timestamp", "last_turn_at"):
                    instant = when.parse_instant(fm.get(key))
                    if instant is not None:
                        days.append(when.local_day(instant, self.tz).isoformat())
                if days:
                    names = frozenset(project_birth.fold(n) for n in repo["names"])
                    out.append((str(repo["family"]), names, tuple(sorted(set(days))), str(repo.get("remote") or ""),
                                *project_birth.session_span(fm)))
            self._repo_sessions = out
        return self._repo_sessions

    def page_repo_families(self, page: str, fm: dict) -> tuple[set[str], frozenset[str]]:
        """``(families, folded names)`` of a project page's repository: the family it was born from and the
        page's own names and aliases, which a checkout's folder name must fold to.

        G110 D2a (review of #558, round 3): a shared hashed remote never lends a page activity on its own. It proves
        the same repository, not the same project — a template reused under another name looks exactly like a
        rename — so a page's activity follows its judged identity: a checkout renamed and judged the same is joined
        by Sleep, which adds the new name as an alias, and the name rule here then brings its sessions."""
        family = str(project_birth.born_repo(fm).get("family") or "")
        folds = frozenset(project_birth.name_folds({"name": fm.get("name") or page,
                                                    "aliases": fm.get("aliases") or []}))
        return {family} - {""}, folds

    def page_repo_sessions(self, page: str, fm: dict) -> list[tuple]:
        """The sessions that ran in a project page's repository (:meth:`page_repo_families`)."""
        if not self.repo_sessions():
            return []
        families, folds = self.page_repo_families(page, fm)
        listed = self.listed_remotes(fm)
        current = self.current_remotes() if listed else {}
        return [s for s in self.repo_sessions() if s[0] in families or (s[1] & folds) or current.get(s[0]) in listed]

    def current_remotes(self) -> dict[str, str]:
        """``family → the remote its checkout points at now`` over the observed sessions, once per request."""
        if self._current_remotes is None:
            self._current_remotes = project_birth.current_remotes([(s[0], s[3], s[4], s[5]) for s in self.repo_sessions()])
        return self._current_remotes

    def listed_remotes(self, fm: dict) -> set[str]:
        """The salted hashes of the repositories the person or a trusted agent named on a project (ruling 56): a session
        whose checkout points at one NOW is in a repository they named as the project's, which is why this may tie where a
        shared remote alone never does (:meth:`page_repo_families`). Cicada's own ``how: origin`` link names nothing, so it
        is left out (`github_repos.named_urls`). Compared, never stored; empty with no salt."""
        from api.services import github_repos

        urls = github_repos.named_urls(fm)
        if not urls:
            return set()
        if self._salt is _UNREAD:
            self._salt = github_repos._salt()
        return {h for u in urls if (h := github_repos.remote_hash(u, self._salt))}

    def grouped(self) -> dict[tuple[str, ...], list[str]]:
        """The episodes a provider's own project id or a relaying app's word groups, once per request:
        ``("provider", provider, id)`` and ``("relay", folded name)`` → episode ids (`project_conversations`' provider
        and relay signals). Frontmatter only."""
        if self._grouped is None:
            from api.services.project_conversations import ep_provider, ep_relay_project

            out: dict[tuple[str, ...], list[str]] = {}
            for ep, f in self.episodes.items():
                fm = f.frontmatter or _EMPTY
                if "provider_project" in fm and (p := ep_provider(fm)) is not None:
                    out.setdefault(("provider", *p), []).append(ep)
                if "relay" in fm and (said := ep_relay_project(fm)) is not None:
                    out.setdefault(("relay", project_birth.fold(said)), []).append(ep)
            self._grouped = out
        return self._grouped

    def _fm(self, eid: str) -> dict:
        """`fm` without the copy, for this class's own reads (the list asks for every page's type and status)."""
        f = self.entities.get(eid)
        return (f.frontmatter or _EMPTY) if f else _EMPTY

    @property
    def stems(self) -> list[str]:
        """Every page id, sorted once per request."""
        if self._stems is None:
            self._stems = sorted(self.entities)
        return self._stems

    def live(self, eid: str | None) -> bool:
        return bool(eid) and eid in self.entities and str(self._fm(eid).get("status") or "active") != "dropped"

    def type_of(self, eid: str | None) -> str | None:
        return str(self._fm(eid).get("type") or "") or None if eid else None

    def name(self, eid: str) -> str:
        return str(self._fm(eid).get("name") or eid.replace("-", " ").title())

    def body(self, eid: str) -> str:
        if eid not in self._bodies:
            try:
                self._bodies[eid] = self.entities[eid].body()
            except Exception:  # noqa: BLE001 — one unreadable page never fails the read
                self._bodies[eid] = ""
        return self._bodies[eid]

    def all_claims(self, eid: str) -> list[Claim]:
        """Every claim on the page, records included (successor lookups need them)."""
        if eid not in self._all:
            f = self.entities.get(eid)
            self._all[eid] = _cached_claims(f, lambda: self.body(eid)) if f is not None else []
        return self._all[eid]

    def claims(self, eid: str) -> list[Claim]:
        """Beliefs only: records dropped (`is_record`), withdrawn claims dropped —
        a claim someone said was wrong never becomes a fact chip. Once per page
        per request: the list reads the owner page for every project."""
        if eid not in self._beliefs:
            page = self.all_claims(eid)
            records = {c.id for c in page if is_record(c)}
            self._beliefs[eid] = [c for c in page if c.id not in records and (c.superseded_by or "") not in records]
        return self._beliefs[eid]

    def episode_text(self, ep: str) -> str | None:
        if ep not in self._texts:
            f = self.episodes.get(ep)
            try:
                self._texts[ep] = f.body() if f else None
            except Exception:  # noqa: BLE001
                self._texts[ep] = None
        return self._texts[ep]

    def names(self) -> dict[str, str]:
        if self._names is None:
            idx: dict[str, str] = {}
            direct: dict[str, str] = {}
            for stem in self.stems:
                fm = self.entities[stem].frontmatter or {}
                keys = [stem, stem.replace("-", " ")]
                name = str(fm.get("name") or "").strip()
                if name:
                    keys += [name, sanitize_id(name)]
                for k in keys:
                    direct.setdefault(k.strip().lower(), stem)
                keys += [str(a) for a in (fm.get("aliases") or []) if str(a).strip()]
                for k in keys:
                    idx.setdefault(k.strip().lower(), stem)
            self._names, self._direct = idx, direct
            self._names_epoch.names, self._names_epoch.direct = idx, direct
        return self._names

    def reverse_target(self, ref) -> tuple[str | None, bool]:
        """`(page, by alias)` a claim's object names, for the reverse layer (§6.4): `resolve`, except that an alias
        shorter than 3 characters names nothing — the detail's `_tree_names` guard (a two-letter alias would match
        every claim that happens to say it)."""
        text = str(ref or "")
        hit = self._reverse.get(text)
        if hit is None:
            target = self.resolve(text)
            alias = False
            if target is not None:
                raw, lower, sanitized = _ref_keys(text)
                self.names()
                alias = raw != target and self._direct.get(lower) != target and self._direct.get(sanitized) != target
                if alias and len(raw) < 3:
                    target = None
            hit = self._reverse[text] = (target, alias)
        return hit

    def resolve(self, ref) -> str | None:
        text = str(ref or "")
        hit = self._resolved.get(text, _MISS)
        if hit is _MISS:
            raw, lower, sanitized = _ref_keys(text)
            if not raw:
                hit = None
            elif raw in self.entities:
                hit = raw
            else:
                idx = self.names()
                hit = idx.get(lower) or idx.get(sanitized)
            self._resolved[text] = hit
        return hit

    def owner(self) -> str | None:
        if self._owner is _MISS:
            self._owner = self._find_owner()
        return self._owner

    def in_repos(self) -> list[tuple[str, dict]]:
        """The episodes whose hook saw a folder, with their headers, once per request: the list asks for every project."""
        if self._in_repos is None:
            self._in_repos = [(ep, fm) for ep, f in self.episodes.items() if "workspace_identity" in (fm := f.frontmatter or {})]
        return self._in_repos

    def _find_owner(self) -> str | None:
        for stem in self.stems:
            if (self.entities[stem].frontmatter or {}).get("owner") is True:
                return stem
        try:
            from api.services import owner_identity

            oid = owner_identity.resolve_observer(self.path, None)
        except Exception:  # noqa: BLE001
            return None
        return oid if oid in self.entities else None

    def session_episodes(self, sid: str) -> list[str]:
        if self._sessions is None:
            self._sessions = {}
            for ep, f in sorted(self.episodes.items()):
                s = str((f.frontmatter or {}).get("session_id") or "").strip()
                if s:
                    self._sessions.setdefault(s, []).append(ep)
        return self._sessions.get(sid, [])

    def ep_key(self, ep: str) -> tuple:
        """`(sort key, instant)` of an episode's `timestamp`, once per request:
        `_anchor` asks for the same episode for every claim citing it."""
        hit = self._ep_keys.get(ep)
        if hit is None:
            from api.services import episode_ids

            ts = (self.episodes[ep].frontmatter or {}).get("timestamp")
            hit = self._ep_keys[ep] = (episode_ids.timestamp_sort_key(ts), when.parse_instant(ts))
        return hit

    def timed(self, ep: str) -> bool:
        """An episode of this bank whose date is a mention's — never a memory export entry ("facts yes,
        activity no", owner 2026-10-08: its date is the summary's, not when anything in it came up)."""
        hit = self._timed.get(ep)
        if hit is None:
            f = self.episodes.get(ep)
            hit = self._timed[ep] = f is not None and episode_time.counts_as_activity(f.frontmatter)
        return hit

    def untimed_only(self, claim: Claim) -> bool:
        """Every episode the claim cites in this bank is a memory export entry: a fact with no activity day."""
        eps = [e for e in _claim_episodes(claim) if e in self.episodes]
        return bool(eps) and not any(self.timed(e) for e in eps)

    def charge(self) -> bool:
        self.scanned += 1
        if self.scanned > MAX_SCAN_PAGES:
            self.partial = True
            return False
        return True

    def claims_naming(self, tree: list[str]) -> dict[str, list[Claim]]:
        """Pages outside `tree` with a node claim whose object resolves into it
        (§6.4's reverse claims). The FTS claim table answers first; while it builds,
        a raw prefilter reads pages whose text names a tree id, under the budget."""
        targets = set(tree)
        rows = search_index.claim_rows(self.path)
        if rows is not None:
            # Every indexed claim's object, resolved here exactly as below: the pages naming the tree by id, name or
            # alias — one rule with the list's (R-PJB19), and no MATCH over the names.
            subjects = [ref for ref, items in rows if any(self.reverse_target(obj)[0] in targets for obj, _ in items)]
        else:
            # The raw scan is what §6.6 caps: EVERY page read is charged (not only the ones that
            # match), so a 2,500-page bank with no index reads at most MAX_SCAN_PAGES and says
            # `partial`. Needles are ids AND names, lower-cased, like the FTS phrase — a claim whose
            # object is a display name ("Rover Arm Project") must be found on both paths.
            needles = {n.lower() for t in tree for n in (t, self.name(t)) if n}
            subjects = []
            for stem, f in sorted(self.entities.items()):
                if stem in targets:
                    continue
                if not self.charge():
                    break
                try:
                    raw = f.path.read_text(encoding="utf-8").lower()
                except OSError:
                    continue
                if any(n in raw for n in needles):
                    subjects.append(stem)
        out: dict[str, list[Claim]] = {}
        for s in subjects:
            if s in targets or not self.live(s):
                continue
            found = [c for c in self.claims(s) if c.object_kind in _NODE and not is_value_predicate(c.predicate)
                     and self.reverse_target(c.object)[0] in targets]
            if found:
                out[s] = found
        return out

    def prefetch_citing(self, episodes: list[str]) -> None:
        """One index read for every moment's episode instead of one reader per
        episode (R-PJB9's bench: ~75 reader opens were a third of a build).
        A miss leaves `co_cited` on its own per-episode path and fallback."""
        found = search_index.pages_citing_many(self.path, [e for e in episodes if e not in self._citing])
        if found is not None:
            self._citing.update(found)

    def co_cited(self, episode: str) -> list[tuple[str, Claim]]:
        """Every claim with a SPAN into `episode` (R-PJB20)."""
        pages = self._citing.get(episode)
        if pages is None:
            pages = search_index.pages_citing(self.path, episode)
        if pages is None:
            from api.services import provenance

            paths, partial = provenance._candidate_pages(self.path, episode)
            self.partial = self.partial or partial
            pages = [p.stem for p in paths]
        out = []
        for page in pages:
            if not self.live(page):
                continue
            for c in self.claims(page):
                if any(e.is_span() and e.episode == episode for e in c.evidence):
                    out.append((page, c))
        return out


@dataclass(frozen=True)
class _Anchor:
    episode: str | None
    day: str
    at: str | None
    basis: str                    # turn | episode | day
    span: Evidence | None


def _anchor(bank: _Bank, claim: Claim) -> _Anchor | None:
    """§6.1: the earliest evidence episode, else `source_episodes[0]`, else
    `valid_from` alone. The turn's own time wins over the episode's (G118).
    A memory export entry is never an anchor: a claim cited only by one is a
    fact with no day here, and its `valid_from` (the export's date) is not used."""
    if bank.untimed_only(claim):
        return None
    spans = [e for e in claim.evidence if e.is_span() and bank.timed(e.episode)]
    candidates = [e.episode for e in spans] or [ep for ep in claim.source_episodes if bank.timed(ep)]
    if not candidates:
        day = _day(claim.valid_from)
        return _Anchor(None, day, None, "day", None) if day else None
    ep = min(candidates, key=lambda e: (bank.ep_key(e)[0], e))
    span = next((e for e in spans if e.episode == ep), None)
    instant, basis = None, "episode"
    if span is not None:
        times = _turn_times(bank.episodes[ep], lambda: bank.episode_text(ep))
        if times:
            instant = when.parse_instant(_turn_ts(times, span.start))
            basis = "turn" if instant else "episode"
    if instant is None:
        instant = bank.ep_key(ep)[1]
    if instant is None:
        day = _day(claim.valid_from)
        return _Anchor(ep, day, None, "day", span) if day else None
    return _Anchor(ep, when.local_day(instant, bank.tz).isoformat(), when.utc_z(instant), basis, span)


def _repo_days(bank: _Bank, tree: list[str]) -> set[str]:
    """The local days an agent session ran in the repository of a tree page: the repository the page was born from
    (its ``born`` family) or one named for it (``project_birth.repo_match``'s name rule). A session in the repository
    is the project being worked on, said or not (2026-10-23: a project developed every day read "planned" because
    the live session was not consolidated yet). The same hashed remote counts too (`_Bank.page_repo_sessions`)."""
    if not bank.repo_sessions():
        return set()
    days: set[str] = set()
    for page in tree:
        for session in bank.page_repo_sessions(page, bank._fm(page)):
            days.update(session[2])
    return days


def _tied_days(bank: _Bank, root: str) -> set[str]:
    """The local days of the conversations tied to the project that no claim may cite yet (2026-10-28), and the day the
    person started it in the app or their shell (2026-11-04): tied by hand
    (``conversations_added``), by the provider's own project id the page records, or by the relaying app's word —
    `project_conversations`' added, provider and relay signals; an untied one (``conversations_removed``) never
    counts. A conversation is activity on its own day, read or not, as a repository session is (`_repo_days`)."""
    fm = bank._fm(root)
    eps = set(project_ownership.tied(fm, project_ownership.ADDED_KEY))
    ids = project_ownership.provider_projects(fm)
    grouped = bank.grouped()
    for r in ids:
        eps.update(grouped.get(("provider", str(r["provider"]), str(r["id"])), ()))
    if grouped:
        for name in project_birth._names({"name": fm.get("name") or root, "aliases": fm.get("aliases") or []}):
            eps.update(grouped.get(("relay", project_birth.fold(name)), ()))
    eps -= set(project_ownership.tied(fm, project_ownership.REMOVED_KEY))
    days = {d for ep in eps if ep in bank.episodes and (d := _ep_day(bank, ep))}
    # Owner 2026-11-04 (New project as a page): the day the person started it in the app or their shell is activity —
    # a project they made a moment ago is in motion, never under Past as "Nothing heard yet".
    # Ruling 56: so is the day they adopted a page that was already there.
    mine = fm.get(project_ownership.MINE_KEY)
    if isinstance(mine, dict) and mine.get("via") in (project_ownership.VIA_APP, project_ownership.VIA_CLI) \
            and (d := _day(mine.get("day"))):
        days.add(d)
    return days


def _parents(bank: _Bank) -> tuple[dict[str, str], dict[str, list[str]]]:
    """`(parent_of, children)` over every live project page, built once per
    request: `list_projects` asks for every project's tree, and rebuilding
    this per root made the list O(projects²) in page walks (R-PJB9's bench)."""
    if bank._parents is None:
        parent_of: dict[str, str] = {}
        for stem in bank.stems:
            if bank.type_of(stem) != "project" or not bank.live(stem):
                continue
            for c in bank.claims(stem):
                if c.predicate == "part-of":
                    p = bank.resolve(c.object)
                    if p and p != stem and bank.type_of(p) == "project":
                        parent_of[stem] = p
                        break
        children: dict[str, list[str]] = {}
        for child, p in parent_of.items():
            children.setdefault(p, []).append(child)
        bank._parents = (parent_of, children)
    return bank._parents


def _tree(bank: _Bank, root: str) -> tuple[list[str], str | None]:
    """`(tree, parent of root)`. R-PJB4: `project` pages only; a `part-of` claim,
    current or closed, links a child to a parent; depth 2."""
    parent_of, children = _parents(bank)
    out, frontier = [root], [root]
    for _ in range(TREE_DEPTH):
        frontier = [k for p in frontier for k in sorted(children.get(p, [])) if k not in out]
        out += frontier
    return out, parent_of.get(root)


def _neg(day: str) -> str:
    """Digits inverted so an ascending sort reads newest first (the
    `inbox_service._neg_date_key` trick, inlined so the read model never imports
    the inbox service)."""
    return "".join(str(9 - int(ch)) if ch.isdigit() else ch for ch in day)


def _header(bank: _Bank, eid: str) -> dict:
    """Ruling 45: a project's `mine`, `mineVia`, the person's `description` and who set it — and the one line the list
    shows, which is that description when there is one (Sleep's first line otherwise)."""
    fm = bank.fm(eid)
    via = project_ownership.mine_via(fm, logged_progress=project_ownership.logged_progress(bank.claims(eid)))
    desc = project_ownership.description(fm) or None
    by = project_ownership.description_by(fm)
    return {"mine": via is not None, "mine_via": via, "description": desc,
            "description_by": ProjectDescriptionBy(**{k: str(v) for k, v in by.items()
                                                      if k in ("by", "day", "session") and v})
            if by and desc else None,
            "finished_on": project_ownership.finished_on(fm),
            "one_liner": project_ownership.first_line(desc)[:120] if desc else _one_liner(bank, eid)}


def _knowledge(memory_path: Path, fm: dict) -> list[ProjectKnowledge]:
    """The addendum: what a provider project carried — Claude's instructions as a span into the imported episode (shown
    only while the episode still holds those bytes), and its documents by name."""
    out = []
    for row in project_ownership.provider_projects(fm):
        span = row.get("instructions") if isinstance(row.get("instructions"), dict) else {}
        text = None
        start = end = None
        ep = str(row.get("episode") or "") or None
        if ep and span:
            body = evidence.source_text(memory_path, ep)
            try:
                start, end = int(span.get("start")), int(span.get("end"))
            except (TypeError, ValueError):
                start = end = None
            if body is not None and start is not None and 0 <= start < end <= len(body) and evidence.span_status(
                    body, end=end, hash=str(span.get("hash") or "")) in (evidence.SPAN_CURRENT, evidence.SPAN_GROWN):
                text = body[start:end]
            else:
                start = end = None
        out.append(ProjectKnowledge(provider=str(row["provider"]), project_id=str(row["id"]),
                                    name=str(row.get("name") or ""), episode=ep, instructions=text, start=start,
                                    end=end, docs=[str(d) for d in row.get("docs") or [] if isinstance(d, str)][:50]))
    return out


def _one_liner(bank: _Bank, eid: str) -> str:
    """A page's one line, across requests per page stamp: the list asks it of every project, and reading 700 bodies
    per read was ~30 ms of it."""
    f = bank.entities.get(eid)
    if f is None:
        return _one_line_summary(strip_claims_block(bank.body(eid)), limit=120)
    key = str(f.path)
    hit = _ONE_LINERS.get(key)
    if hit is not None and hit[0] == (f.mtime_ns, f.size):
        return hit[1]
    line = _one_line_summary(strip_claims_block(bank.body(eid)), limit=120)
    if len(_ONE_LINERS) >= _CLAIMS_CACHE_MAX:
        _ONE_LINERS.clear()
    _ONE_LINERS[key] = ((f.mtime_ns, f.size), line)
    return line


_ONE_LINERS: dict[str, tuple[tuple[int, int], str]] = {}


def _words(predicate: str) -> str:
    return (predicate or "").replace("-", " ")


def _neighbours(bank: _Bank, tree: list[str], owner: str | None,
                reverse: dict[str, list[Claim]]) -> dict[str, dict]:
    """Current graph neighbours of the tree (§6.4): open node claims out of a
    tree page, and open claims into it from any page but the owner's — the
    owner is "You" on every moment, never a member of the cluster."""
    out: dict[str, dict] = {}
    targets = set(tree)

    def add(member: str, claim: Claim, phrase: str) -> None:
        row = out.setdefault(member, {"count": 0, "last": None, "phrases": Counter()})
        row["count"] += 1
        day = None if bank.untimed_only(claim) else _day(claim.valid_from)
        if day and (row["last"] is None or day > row["last"]):
            row["last"] = day
        row["phrases"][phrase] += 1

    for page in tree:
        for c in bank.claims(page):
            if not _open(c) or c.object_kind not in _NODE:
                continue
            obj = bank.resolve(c.object)
            if obj and obj not in targets and obj != owner and bank.live(obj):
                add(obj, c, f"this project {_words(c.predicate)}")
    for subject, claims in sorted(reverse.items()):
        if subject == owner or subject in targets or not bank.live(subject):
            continue
        for c in claims:
            if _open(c):
                add(subject, c, f"{_words(c.predicate)} this project")
    return out


def _project_links(bank: _Bank) -> dict[str, set[str]]:
    """`{page: {live project pages linked to it by an open node claim, either
    way}}` — one pass over every project page's open node claims."""
    links: dict[str, set[str]] = {}
    for stem in bank.stems:
        if bank.type_of(stem) != "project" or not bank.live(stem):
            continue
        for c in bank.claims(stem):
            if _open(c) and c.object_kind in _NODE:
                obj = bank.resolve(c.object)
                if obj and obj != stem:
                    links.setdefault(obj, set()).add(stem)
    return links


def _commons(bank: _Bank, neighbours: dict[str, dict]) -> set[str]:
    """R-PJ20: a member linked to more than `COMMONS_DEGREE` projects is the
    commons (a hub tool everyone uses) — shown under "also uses", and its
    claims never ride into a project's moments."""
    if not neighbours:
        return set()
    links = _project_links(bank)
    out: set[str] = set()
    for member in neighbours:
        projects = set(links.get(member, set()))
        for c in bank.claims(member):
            if _open(c) and c.object_kind in _NODE:
                obj = bank.resolve(c.object)
                if obj and obj != member and bank.type_of(obj) == "project" and bank.live(obj):
                    projects.add(obj)
        if len(projects) > COMMONS_DEGREE:
            out.add(member)
    return out


def _candidates(bank: _Bank, tree: list[str], owner: str | None, members: list[str],
                reverse: dict[str, list[Claim]]) -> tuple[list[tuple[Claim, str, _Anchor]], set[str]]:
    """§6.1's three layers of candidate claims: (a) every claim on a tree page;
    (b) reverse claims — the owner's at any validity (what the person did on
    the project stays their history), other pages' only while open; (c) member
    pages' claims anchored inside the live window (a)+(b) spans, so a busy
    tool's old life never floods a young project."""
    rows: list[tuple[Claim, str, _Anchor]] = []
    seen: set[str] = set()
    core: set[str] = set()

    def take(c: Claim, page: str) -> _Anchor | None:
        if c.id in seen or is_event(c):      # an event is its own row (T5), never a moment's fact
            return None
        a = _anchor(bank, c)
        if a is None:
            return None
        seen.add(c.id)
        rows.append((c, page, a))
        return a

    for page in tree:
        for c in bank.claims(page):
            if take(c, page):
                core.add(c.id)
    targets = set(tree)
    if owner and bank.live(owner):
        for c in bank.claims(owner):
            if c.object_kind in _NODE and bank.resolve(c.object) in targets and take(c, owner):
                core.add(c.id)
    for subject, claims in sorted(reverse.items()):
        if subject == owner:
            continue
        for c in claims:
            if _open(c) and take(c, subject):
                core.add(c.id)
    days = [a.day for _, _, a in rows if a.day]
    if days and members:
        lo, hi = min(days), max(days)
        for m in members:
            if not bank.live(m):
                continue
            for c in bank.claims(m):
                if c.id in seen or is_event(c):
                    continue
                a = _anchor(bank, c)
                if a is not None and lo <= a.day <= hi:
                    seen.add(c.id)
                    rows.append((c, m, a))
    return rows, core


def _object_label(bank: _Bank, c: Claim) -> str:
    if c.object_kind in _NODE:
        obj = bank.resolve(c.object)
        if obj:
            return bank.name(obj)
    return str(c.object or "")


def _fact(bank: _Bank, page: str, c: Claim) -> TimelineFact:
    """R-PJ14: `said` while open; `ended` when closed at its own stated end
    with nothing after it; `changed` when an open successor replaced it."""
    subject = bank.resolve(c.subject) or page
    phrase = f"{bank.name(subject) if subject in bank.entities else c.subject} {_words(c.predicate)} " \
             f"{_object_label(bank, c)}".strip()
    state, was, now = "said", None, None
    if not _open(c):
        successor = None
        if c.superseded_by:
            successor = next((x for x in bank.all_claims(page) if x.id == c.superseded_by), None)
        if successor is not None and _open(successor) and not is_record(successor):
            state, was, now = "changed", _object_label(bank, c), _object_label(bank, successor)
        elif not c.superseded_by and c.valid_to and claim_expiry.closing_date(c) == _day(c.valid_to):
            state = "ended"
    return TimelineFact(claim_id=c.id, subject=subject, predicate=c.predicate, object=str(c.object or ""),
                        phrase=phrase, state=state, was=was, now=now)


def _quote(bank: _Bank, lead: Claim, page: str, anchor: _Anchor) -> TimelineQuote | None:
    """The moment's washed sentence: the lead's own span (offsets dropped when
    the text moved — the `provenance.episode_citations` rule), else a mention
    found by name at read, said `derived` and never written (G118)."""
    if not anchor.episode:
        return None
    text = bank.episode_text(anchor.episode)
    if text is None:
        return None
    span = anchor.span
    if span is not None:
        status = evidence.span_status(text, end=span.end, hash=span.hash, appendable=True)
        if status == evidence.SPAN_STALE or span.end > len(text):
            return TimelineQuote(episode=anchor.episode, kind=span.kind, status=evidence.SPAN_STALE)
        return TimelineQuote(episode=anchor.episode, start=span.start, end=span.end, kind=span.kind, status=status)
    subject = bank.resolve(lead.subject) or page
    hit = inbox_context.locate_mention(text, bank.name(subject), subject)
    if hit is None:
        return TimelineQuote(episode=anchor.episode, kind="derived", status="derived")
    return TimelineQuote(episode=anchor.episode, start=hit[0], end=hit[1], kind="derived", status="derived")


def _conversation(bank: _Bank, ep: str) -> TimelineConversation | None:
    f = bank.episodes.get(ep)
    if f is None:
        return None
    fm = f.frontmatter or {}
    sid = str(fm.get("session_id") or "").strip()
    cid = sid or str(fm.get("source_id") or "").strip() or None
    try:
        resumable = bool(sid) and bool(bank.transcript_exists(fm.get("project_dir"), sid))
    except Exception:  # noqa: BLE001 — a resumability probe never fails the read
        resumable = False
    return TimelineConversation(id=cid, episode_id=ep, title=sensitive_titles.title_shown(str(fm.get("title") or ""), fm),
                                origin=fm.get("origin"), harness=fm.get("harness"), resumable=resumable)


def _participants(bank: _Bank, root: str, owner: str | None,
                  rows: list[tuple[Claim, str, _Anchor]]) -> list[TimelineParticipant]:
    out: list[TimelineParticipant] = []
    seen: set[str] = set()
    for c, page, _ in rows:
        ids = [bank.resolve(c.subject) or page]
        if c.object_kind in _NODE:
            ids.append(bank.resolve(c.object))
        for eid in ids:
            if not eid or eid == root or eid in seen or not bank.live(eid):
                continue
            seen.add(eid)
            fm = bank.fm(eid)
            media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
            out.append(TimelineParticipant(id=eid, name=bank.name(eid), type=bank.type_of(eid),
                                           is_owner=eid == owner, url=(media or {}).get("url")))
    return out


def _lead_key(tree: list[str], owner: str | None, core: set[str] = frozenset()):
    """A moment's facts in order: the claims about the project first (2026-10-23: the owner's page was an equal, so
    "<owner> syncs a drive" led a moment of a project the conversation named once), then the person's own words,
    then the longest span."""
    def key(row):
        c, page, a = row
        span = a.span
        subject = c.subject if c.subject else page
        return (0 if c.id in core else 1,
                0 if span is not None and span.kind == "user" else 1,
                0 if subject in tree or subject == owner or page in tree or page == owner else 1,
                -((span.end - span.start) if span is not None else 0), c.id)
    return key


def _substantive(core_count: int, total: int) -> bool:
    """Whether a conversation-day discusses the project in substance: :data:`SUBSTANTIVE_CLAIMS` claims about it, or
    at least :data:`SUBSTANTIVE_SHARE` of what was said there (a short conversation about it is one claim of two)."""
    return core_count >= SUBSTANTIVE_CLAIMS or (core_count > 0 and core_count >= SUBSTANTIVE_SHARE * max(total, 1))


def _moments(bank: _Bank, root: str, tree: list[str], owner: str | None,
             rows: list[tuple[Claim, str, _Anchor]], suppressed: set[str], commons: set[str],
             core: set[str] = frozenset()) -> list[TimelineItem]:
    """Claims grouped by (anchor episode, local day) — one moment per
    conversation per day — widened by span co-citation (R-PJB20) so the
    moment carries what the conversation said around the project too.

    2026-10-23 (live test): a moment is listed only where the project is discussed in substance (``_substantive``
    over ``core``, the claims about the project itself — §6.1 layers a and b): a conversation of two hundred facts
    that names the project once, or one only a member page's claims reach, is not the project's history. Its claims
    lead the moment's facts, so the line and its quote say what was said about the project."""
    groups: dict[tuple[str, str], list[tuple[Claim, str, _Anchor]]] = {}
    for c, page, a in rows:
        if a.episode and a.episode in suppressed:
            continue
        groups.setdefault((a.episode or "", a.day), []).append((c, page, a))
    items: list[TimelineItem] = []
    bank.prefetch_citing(sorted({key[0] for key, group in groups.items()
                                 if key[0] and any(c.id in core for c, _, _ in group)}))
    for (ep, day), group in sorted(groups.items()):
        about = sum(1 for c, _, _ in group if c.id in core)
        if not about:
            continue
        said = len(group)
        if ep:
            have = {c.id for c, _, _ in group}
            for page, c in bank.co_cited(ep):
                if c.id in have or is_event(c):
                    continue
                a = _anchor(bank, c)
                if a is not None and a.episode == ep and a.day == day:
                    have.add(c.id)
                    said += 1
                    if page not in commons:
                        group.append((c, page, a))
        if not _substantive(about, said):
            continue
        group.sort(key=_lead_key(tree, owner, core))
        lead, lead_page, lead_anchor = group[0]
        facts = [_fact(bank, page, c) for c, page, _ in group]
        pages = {page for _, page, _ in group}
        if root in pages:
            via = None
        else:
            via = next((t for t in tree if t in pages), lead_page)
        people = _participants(bank, root, owner, group)
        items.append(TimelineItem(
            kind="moment", id=f"m:{ep}:{day}" if ep else f"m:{day}:{lead.id}", day=day, at=lead_anchor.at,
            date_basis=lead_anchor.basis, state=facts[0].state, via=via,
            project=next((t for t in tree if t in pages), None), text=facts[0].phrase,
            facts=facts[:FACTS_SHOWN], more_facts=max(0, len(facts) - FACTS_SHOWN),
            participants=people[:PARTICIPANTS_SHOWN], participants_total=len(people),
            quote=_quote(bank, lead, lead_page, lead_anchor),
            conversation=_conversation(bank, ep) if ep else None))
    return items


def _due_name(claim: Claim, page_name: str) -> str:
    text = _ISO_DAY.sub(" ", _DUE_WORD.sub(" ", claim.text or ""))
    text = re.sub(r"\s+", " ", text).strip(" ,;:-\u2014–\t")
    return text or page_name


def _link_target(c: Claim) -> str | None:
    """A chain link's planned day: a milestone's `target`, a `due`'s own date."""
    return _day(c.target) if c.predicate == MILESTONE else claim_expiry.stated_end(c)


def _milestone_chain(bank: _Bank, page: str, head: Claim) -> list[Claim]:
    """The head, then `supersedes` back through the slot, newest first, across
    the G17 `due` the first real milestone replaced (R-PJ4) — that is where a
    slip shows. A withdrawn link is skipped, never followed into: its
    successor already carries the chain on (R-PJB28)."""
    page_claims = bank.all_claims(page)
    records = {x.id for x in page_claims if is_record(x)}
    chain, seen, cur = [head], {head.id}, head
    while cur.supersedes and cur.supersedes not in seen:
        nxt = next((x for x in page_claims if x.id == cur.supersedes and x.predicate in (MILESTONE, "due")), None)
        if nxt is None:
            break
        seen.add(nxt.id)
        if (nxt.superseded_by or "") not in records:
            chain.append(nxt)
        if nxt.predicate != MILESTONE:
            break
        cur = nxt
    return chain


def _milestones(bank: _Bank, tree: list[str]) -> list[MilestoneRow]:
    """PJ-3's `milestone` slots first: the open head per slug on each tree page
    (a slot whose only open claim was withdrawn has no head and is not listed —
    R-PJB28), its chain, and `moved` when an earlier link planned another day.
    A done head stays the open head: "done on Aug 9" is a current truth.

    Then R-PJB21 read-compat: a G17 `due` with a date is a milestone — open →
    planned; closed at its own stated end with nothing after it → passed with
    no word (never "missed": nobody said so); closed any other way → dropped;
    superseded → not listed (the milestone chain carries it). An open claim's
    `expected_end` is a tick (`source: expectedEnd`), never a goal."""
    root = tree[0]
    rows: list[MilestoneRow] = []
    slugs: set[str] = set()

    def slug_for(base: str) -> str:
        slug, n = base, 2
        while slug in slugs:
            slug, n = f"{base}-{n}", n + 1
        slugs.add(slug)
        return slug

    for page in tree:
        # One row per (page, slug) — the slot is the identity PATCH and PJ-5 key
        # on. When an agent's state sits beside the person's open head (rule 3),
        # the person's head is the row; the agent's reading lives in the
        # divergence item, never as a second row that doubles the progress
        # count (G141 final review).
        heads: dict[str, Claim] = {}
        for c in bank.claims(page):
            if c.predicate != MILESTONE or not _open(c) or not c.object:
                continue
            held = heads.get(str(c.object))
            if held is None or (is_human(c) and not is_human(held)):
                heads[str(c.object)] = c
        for c in heads.values():
            # The real slug, never de-duplicated: it is what `progress.advance`
            # keys the slot on, and `on` tells two pages' same-named slots apart.
            slugs.add(str(c.object))
            chain = _milestone_chain(bank, page, c)
            target = _day(c.target)
            rows.append(MilestoneRow(
                slug=str(c.object), name=c.text or str(c.object), status=c.status or "planned", target=target,
                done_on=_day(c.valid_from) if c.status == "done" else None,
                moved=any((t := _link_target(x)) is not None and t != target for x in chain[1:]),
                source="milestone", on=page if page != root else None, claim_id=c.id,
                chain=[claim_to_model(x, turns=bank.turns) for x in chain]))
    for page in tree:
        for c in bank.claims(page):
            if c.predicate == "due":
                target = claim_expiry.stated_end(c)
                if target is None or c.superseded_by:
                    continue
                if _open(c):
                    status = "planned"
                elif claim_expiry.closing_date(c) == _day(c.valid_to):
                    status = "passed-no-word"
                else:
                    status = "dropped"
                rows.append(MilestoneRow(slug=slug_for(f"due-{target}"), name=_due_name(c, bank.name(page)),
                                         status=status, target=target, source="due",
                                         on=page if page != root else None, claim_id=c.id,
                                         chain=[claim_to_model(c, turns=bank.turns)]))
            elif c.expected_end and _open(c):
                end = _day(c.expected_end)
                if end is None:
                    continue
                rows.append(MilestoneRow(slug=slug_for(f"end-{end}"), name=c.text or bank.name(page),
                                         status="planned", target=end, source="expectedEnd",
                                         on=page if page != root else None, claim_id=c.id,
                                         chain=[claim_to_model(c, turns=bank.turns)]))
    planned = sorted((m for m in rows if m.status == "planned"),
                     key=lambda m: (m.target is None, m.target or "", m.slug))
    rest = sorted((m for m in rows if m.status != "planned"), key=lambda m: (m.target or "", m.slug), reverse=True)
    return planned + rest


def _linked(bank: _Bank, p: dict) -> tuple[str | None, bool]:
    """`(page, derived)` for one participant: the stored `entity` while it is a
    live page; else its `surface` resolved by name or alias at read — the
    relink R-PJ9 allows for a page merged, archived or made after the write,
    said `derived` and never written back."""
    eid = str(p.get("entity") or "")
    if eid and bank.live(eid):
        return eid, False
    ref = bank.resolve(p.get("surface"))
    if ref and bank.live(ref):
        return ref, True
    return None, False


def _events(bank: _Bank, tree: list[str], owner: str | None,
            owner_events: list[tuple[Claim, set[str]]] | None = None) -> list[tuple[Claim, str]]:
    """§6.1 layer 2: event claims on the tree's pages, plus the owner page's
    events that name a tree page (by id, or by a name at read — a happening
    outside any project that is still about this one). `claims()` has already
    dropped withdrawn ones. `owner_events` is :func:`_owner_events`, passed by a
    caller that asks for many trees (the list) so the owner page is linked once."""
    out: list[tuple[Claim, str]] = []
    seen: set[str] = set()
    for page in tree:
        for c in bank.claims(page):
            if is_event(c) and c.id not in seen:
                seen.add(c.id)
                out.append((c, page))
    targets = set(tree)
    if owner and owner not in targets and bank.live(owner):
        for c, linked in (_owner_events(bank, owner) if owner_events is None else owner_events):
            if c.id not in seen and linked & targets:
                seen.add(c.id)
                out.append((c, owner))
    return out


def _owner_events(bank: _Bank, owner: str) -> list[tuple[Claim, set[str]]]:
    """The owner page's events, each with the live pages its participants name, in page order."""
    return [(c, {_linked(bank, p)[0] for p in c.participants} - {None})
            for c in bank.claims(owner) if is_event(c)]


def _happening(bank: _Bank, owner: str | None, c: Claim, page: str) -> TimelineItem:
    """One `happened` claim as a row: its day is `valid_from` (when it
    happened, never when it was written), its quote the first span it cites,
    `verbatim` when the words are the person's own Log sentence (R-PJ23)."""
    span = next((e for e in c.evidence if e.is_span() and e.episode in bank.episodes), None)
    quote = conversation = None
    if span is not None:
        quote = _quote(bank, c, page, _Anchor(span.episode, _day(c.valid_from) or "", None, "turn", span))
        conversation = _conversation(bank, span.episode)
    participants = []
    for p in c.participants[:PARTICIPANTS_SHOWN]:
        eid, derived = _linked(bank, p)
        fm = bank.fm(eid) if eid else {}
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        participants.append(TimelineParticipant(
            id=eid, name=bank.name(eid) if eid else str(p.get("surface") or ""), type=bank.type_of(eid),
            role=p.get("role"), surface=p.get("surface"), url=p.get("url") or (media or {}).get("url"),
            is_owner=eid is not None and eid == owner, derived=derived))
    # R4B-1: the embedded claim carries the same first 12 — built from a copy, never a
    # mutation (`_CLAIMS_CACHE` shares Claim objects across requests); the item's total
    # is the honest count.
    shown = replace(c, participants=c.participants[:PARTICIPANTS_SHOWN])
    return TimelineItem(kind="happening", id=c.id, day=_day(c.valid_from), date_basis=c.date_basis,
                        state=c.status, project=page, text=c.text or "", participants=participants,
                        participants_total=len(c.participants), quote=quote,
                        conversation=conversation, claim=claim_to_model(shown, turns=bank.turns), verbatim=is_persons_words(c))


def _last_heard(bank: _Bank, c: Claim) -> str:
    """§6.2: the thread's newest sign of life — its own day, `recorded_at` (what
    "Still going" moves), every episode it cites, and every episode of the
    sessions it was written in. The quiet clock reads this, never today."""
    days = [d for d in (_day(c.valid_from), _day(c.recorded_at)) if d]
    eps = _claim_episodes(c)
    for sid in c.all_session_ids():
        eps += bank.session_episodes(sid)
    for ep in dict.fromkeys(eps):
        if ep in bank.episodes and (day := _ep_day(bank, ep)):
            days.append(day)
    return max(days) if days else ""


def _threads(bank: _Bank, root: str, events: list[tuple[Claim, str]], *,
             heard: bool = True) -> list[OpenThread]:
    """Open `ongoing` happenings, newest first — what "Now" and "Quiet" read.
    `heard=False` skips `_last_heard` (a scan of every session episode per
    thread): `_state.md`'s `now` row reads only claim/text/since and is built
    on every refresh, so it must not pay for the quiet clock (task-5 review r1)."""
    rows = [(c, page) for c, page in events
            if c.predicate == HAPPENED and c.status == "ongoing" and _open(c) and _day(c.valid_from)]
    rows.sort(key=lambda r: (_neg(_day(r[0].valid_from)), r[0].id))
    return [OpenThread(claim_id=c.id, text=c.text or "", since=_day(c.valid_from),
                       last_heard=(_last_heard(bank, c) if heard else "") or _day(c.valid_from),
                       on=page if page != root else None,
                       verbatim=is_persons_words(c), waiting_on=_waiting_on(bank, c)) for c, page in rows]


def _waiting_on(bank: _Bank, c: Claim) -> str | None:
    """Who an open thread waits on (decision 9's pulse): its first `from` participant that is not the owner — the
    role the one event writer recorded, never a reading of the thread's words."""
    for p in c.participants:
        if str(p.get("role") or "") != "from":
            continue
        eid, _ = _linked(bank, p)
        if eid is not None and eid == bank.owner():
            continue
        name = bank.name(eid) if eid else " ".join(str(p.get("surface") or "").split())
        if name:
            return name
    return None


def _event_members(bank: _Bank, tree: list[str], owner: str | None,
                   events: list[tuple[Claim, str]]) -> tuple[dict[str, dict], list[ClusterMember]]:
    """§6.4: the participants of the tree's events, as cluster rows — linked
    pages weighted by count and recency with their most frequent ROLE (the wire
    carries the role word; "gave you …" is PJ-5 copy), and names no page holds
    yet as `pending` members, so the promotion rule is visible, not hidden."""
    linked: dict[str, dict] = {}
    pending: dict[str, dict] = {}
    targets = set(tree)
    for c, _ in events:
        day = _day(c.valid_from)
        for p in c.participants:
            role = str(p.get("role") or "")
            eid, _derived = _linked(bank, p)
            if eid:
                if eid in targets or eid == owner:
                    continue
                row = linked.setdefault(eid, {"count": 0, "last": None, "roles": Counter()})
            elif p.get("surface") and role != "owner":
                row = pending.setdefault(str(p["surface"]).lower(),
                                         {"name": str(p["surface"]), "count": 0, "last": None, "roles": Counter()})
            else:
                continue
            row["count"] += 1
            row["roles"][role] += 1
            if day and (row["last"] is None or day > row["last"]):
                row["last"] = day
    names = [ClusterMember(name=r["name"], role_phrase=r["roles"].most_common(1)[0][0], last_seen=r["last"],
                           count=r["count"], pending=True)
             for r in sorted(pending.values(), key=lambda r: (-r["count"], r["name"]))]
    return linked, names


def _merge_members(neighbours: dict[str, dict], linked: dict[str, dict]) -> dict[str, dict]:
    """Graph neighbours plus event participants — a copy, so the moment layer's
    member set (§6.1 layer 3) never grows because someone took part in an event."""
    out = {k: {**v, "phrases": Counter(v["phrases"])} for k, v in neighbours.items()}
    for eid, row in linked.items():
        cur = out.setdefault(eid, {"count": 0, "last": None, "phrases": Counter()})
        cur["count"] += row["count"]
        if row["last"] and (cur["last"] is None or row["last"] > cur["last"]):
            cur["last"] = row["last"]
        cur["roles"] = row["roles"]
    return out


def _history(bank: _Bank, tree: list[str]) -> list[TimelineItem]:
    """Legacy `## History` bullets as grey rows. A leading date outside the
    page's plausible life (R-PJB6: created − 1 y … max(created, last seen) + 2 y,
    never "today") is a typo, kept in the text and left undated."""
    items: list[TimelineItem] = []
    for page in tree:
        section = entity_body.parse_sections(strip_claims_block(bank.body(page))).get("History") or ""
        fm = bank.fm(page)
        created = _day(fm.get("created"))
        last = _day(fm.get("last_referenced"))
        lo = hi = None
        if created:
            lo = (date.fromisoformat(created) - timedelta(days=365)).isoformat()
            top = max(created, last or created)
            hi = (date.fromisoformat(top) + timedelta(days=730)).isoformat()
        n = 0
        for line in section.splitlines():
            line = line.strip()
            if not line.startswith("- "):
                continue
            n += 1
            text = line[2:].strip()
            day = None
            m = _HISTORY_DATE.match(text)
            if m and lo and hi and lo <= m.group(1) <= hi and _day(m.group(1)):
                day = m.group(1)
                text = text[m.end():].strip()
            items.append(TimelineItem(kind="history", id=f"h:{page}:{n:03d}", day=day, project=page, text=text))
    return items


def _claim_episodes(c: Claim) -> list[str]:
    eps = list(c.source_episodes or [])
    eps += [e.episode for e in c.evidence if e.is_span() and evidence.is_episode_id(e.episode)]
    return eps


def _conv_key(bank: _Bank, ep: str) -> str:
    fm = bank.episodes[ep].frontmatter or {}
    return str(fm.get("session_id") or "").strip() or str(fm.get("source_id") or "").strip() or ep


def _ep_day(bank: _Bank, ep: str) -> str | None:
    if ep not in bank._ep_days:
        instant = when.parse_instant((bank.episodes[ep].frontmatter or {}).get("timestamp"))
        bank._ep_days[ep] = when.local_day(instant, bank.tz).isoformat() if instant else None
    return bank._ep_days[ep]


def _anchor_day(bank: _Bank, c: Claim) -> str | None:
    """`_anchor(bank, c).day` — the list's only use of an anchor — once per claim per request (a sub-project's
    claims are read again for every tree that holds it; keyed on the object, which the request's caches keep
    alive, and `bank._held` keeps alive too, so no id is reused within the request), without building the
    anchor: the list asks it of every claim about every project (~25k on an 8k-page bank).
    `test_the_list_anchor_day_is_the_anchors` holds the two to one rule."""
    key = id(c)
    hit = bank._anchor_days.get(key, _MISS)
    if hit is not _MISS:
        return hit
    timed = bank.timed
    spans = [e for e in c.evidence if e.is_span() and timed(e.episode)]
    candidates = [e.episode for e in spans] or [ep for ep in c.source_episodes if timed(ep)]
    day: str | None
    if not candidates:
        # No timed episode: a claim every one of whose episodes in this bank is a memory export entry has no day
        # (`untimed_only`); one citing none of this bank's episodes falls back to `valid_from`.
        day = None if any(e in bank.episodes for e in _claim_episodes(c)) else _day(c.valid_from)
    else:
        ep = candidates[0] if len(candidates) == 1 else min(candidates, key=lambda e: (bank.ep_key(e)[0], e))
        span = next((e for e in spans if e.episode == ep), None)
        day = None
        if span is not None:
            ts = _turn_ts(_turn_times(bank.episodes[ep], lambda: bank.episode_text(ep)), span.start)
            if ts:
                day = bank._ts_days.get(ts, _MISS)
                if day is _MISS:
                    instant = when.parse_instant(ts)
                    day = bank._ts_days[ts] = when.local_day(instant, bank.tz).isoformat() if instant else None
        day = day or _ep_day(bank, ep) or _day(c.valid_from)
    bank._anchor_days[key] = day
    bank._held.append(c)
    return day


def _convs(bank: _Bank, c: Claim) -> tuple[tuple[str, str], ...]:
    """`(local day, conversation)` of every timed episode a claim cites or was written in, once per claim per
    request (`_activity`'s unit)."""
    key = id(c)
    hit = bank._claim_convs.get(key)
    if hit is not None:
        return hit
    eps = _claim_episodes(c)
    if c.session_ids or c.session_id:
        for sid in c.all_session_ids():
            eps += bank.session_episodes(sid)
    known = bank._ep_convs
    out = []
    for ep in dict.fromkeys(eps):
        conv = known.get(ep, _MISS)
        if conv is _MISS:
            # Stored as a 1-tuple, so the common one-episode claim shares it instead of allocating its own:
            # every object a read keeps alive is one a full GC pass walks (2026-10-19: 50 ms pauses).
            conv = known[ep] = (((day, _conv_key(bank, ep)),)
                                if bank.timed(ep) and (day := _ep_day(bank, ep)) else None)
        if conv is not None:
            out.append(conv)
    hit = bank._claim_convs[key] = (() if not out else out[0] if len(out) == 1
                                    else tuple(pair for one in out for pair in one))
    bank._held.append(c)               # keyed on id(c): kept alive, so no id is reused within the request
    return hit


def _activity(bank: _Bank, claims: list[Claim]) -> list[ActivityDay]:
    """Distinct conversations per local day, over the `ACTIVITY_DAYS` ending
    at the last active day (§10.1: anchored to data, never to today)."""
    per_day: dict[str, set[str]] = {}
    for c in claims:
        for day, conv in _convs(bank, c):
            per_day.setdefault(day, set()).add(conv)
    if not per_day:
        return []
    last = date.fromisoformat(max(per_day))
    floor = (last - timedelta(days=ACTIVITY_DAYS - 1)).isoformat()
    return [ActivityDay(day=d, n=len(k)) for d, k in sorted(per_day.items()) if d >= floor]


def _tree_names(bank: _Bank, tree: list[str]) -> list[str]:
    names: set[str] = set()
    for page in tree:
        fm = bank.fm(page)
        for n in (page, page.replace("-", " "), str(fm.get("name") or ""),
                  *[str(a) for a in (fm.get("aliases") or [])]):
            n = n.strip()
            if len(n) >= 3:
                names.add(n)
    return sorted(names, key=lambda n: (-len(n), n))


def _pending(bank: _Bank, tree: list[str]) -> PendingConversations:
    """R-PJB5: the Sleep queue, read directly — unprocessed episodes naming a
    tree page. Not FTS, so the count never moves with the index's build state."""
    names = _tree_names(bank, tree)
    if not names:
        return PendingConversations()
    rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", re.I)
    n, newest = 0, None
    for ep, f in sorted(bank.episodes.items()):
        fm = f.frontmatter or {}
        if fm.get("processed"):
            continue
        text = bank.episode_text(ep) or ""
        if not rx.search(text):
            continue
        n += 1
        instant = when.parse_instant(fm.get("timestamp"))
        if instant and (newest is None or instant > newest):
            newest = instant
    return PendingConversations(unconsolidated=n,
                                newest_day=when.local_day(newest, bank.tz).isoformat() if newest else None)


def _conversations(bank: _Bank, claims: list[Claim]) -> list[TimelineConversation]:
    """Grouped like `/entities/{id}/provenance`: session, then source id, else
    the lone episode; newest first, at most `MAX_CONVERSATIONS`."""
    groups: dict[str, str] = {}
    for c in claims:
        for ep in _claim_episodes(c):
            if ep not in bank.episodes:
                continue
            key = _conv_key(bank, ep)
            cur = groups.get(key)
            if cur is None or _sort_ts(bank, ep) > _sort_ts(bank, cur):
                groups[key] = ep
    ordered = sorted(groups.values(), key=lambda ep: (_sort_ts(bank, ep), ep), reverse=True)
    return [conv for ep in ordered[:MAX_CONVERSATIONS] if (conv := _conversation(bank, ep))]


def _sort_ts(bank: _Bank, ep: str) -> str:
    from api.services import episode_ids

    return episode_ids.timestamp_sort_key((bank.episodes[ep].frontmatter or {}).get("timestamp"))


def _member_fact(bank: _Bank, eid: str) -> str:
    t = bank.type_of(eid)
    fm = bank.fm(eid)
    if t in ("tool", "directory"):
        lits = [str(c.object) for c in bank.claims(eid)
                if _open(c) and c.object_kind == "literal" and c.object and not is_event(c)]
        return " · ".join(lits[:3])
    if t == "person":
        # The newest current place (2026-10-27), as the person card names it — never the first one the page lists.
        places = [c for c in bank.claims(eid) if _open(c) and c.predicate == "works-at"]
        c = max(places, key=lambda c: (c.valid_from or "", c.recorded_at or ""), default=None)
        return _object_label(bank, c) if c else ""
    if t == "media":
        media = fm.get("media") if isinstance(fm.get("media"), dict) else {}
        paper = fm.get("paper") if isinstance(fm.get("paper"), dict) else None
        if (media or {}).get("kind") == "paper" or paper is not None:
            p = paper or {}
            return " ".join(x for x in (str(p.get("venue") or ""), str(p.get("published") or "")[:4]) if x)
        return str((media or {}).get("site") or "")
    return ""


def _cluster(bank: _Bank, tree: list[str], neighbours: dict[str, dict], commons: set[str],
             pending: list[ClusterMember] = ()) -> ProjectCluster:
    """§6.4: the pages around the project, grouped by kind, each with one
    fact worth knowing; sub-projects are the tree's own (R-PJB4). An event
    participant's role word wins over a graph phrase; names no page holds yet
    close their group (a document under Documents, anyone else under People)."""
    def member(eid: str) -> ClusterMember:
        row = neighbours.get(eid) or {"count": 0, "last": None, "phrases": Counter()}
        roles = row.get("roles")
        phrase = roles.most_common(1)[0][0] if roles else (
            row["phrases"].most_common(1)[0][0] if row["phrases"] else "")
        return ClusterMember(id=eid, type=bank.type_of(eid), name=bank.name(eid), role_phrase=phrase,
                             fact=_member_fact(bank, eid), last_seen=row["last"], count=row["count"])

    def order(m: ClusterMember):
        return (-m.count, _neg(m.last_seen) if m.last_seen else "~", m.name)

    buckets: dict[str, list[ClusterMember]] = {label: [] for label, _ in GROUPS}
    by_type = {t: label for label, types in GROUPS for t in types}
    buckets["Sub-projects"] = [member(eid) for eid in tree[1:]]
    also: list[ClusterMember] = []
    for eid in sorted(neighbours):
        if eid in commons:
            also.append(member(eid))
            continue
        label = by_type.get(bank.type_of(eid) or "", "Ideas")
        if label == "Sub-projects":
            label = "Ideas"      # a linked project outside the tree is a neighbour, not a child (R-PJB4)
        buckets[label].append(member(eid))
    for label in buckets:
        if label != "Sub-projects":
            buckets[label].sort(key=order)
    # A name no page holds yet goes AFTER the cap (task-5 review r1): `more`
    # counts linked pages only, so "+N more" never includes a name the reply
    # already lists under "Not a page yet". A name is a hint, a page is a fact.
    hints: dict[str, list[ClusterMember]] = {label: [] for label, _ in GROUPS}
    for m in pending:
        hints["Documents" if m.role_phrase == "document" else "People"].append(m)
    groups = []
    for label, _ in GROUPS:
        members = buckets[label]
        if members or hints[label]:
            # R4B-1: hints are capped like pages — a name is a hint, a page is a fact, so the
            # ninth unlinked name adds nothing a person can open; `more` still counts pages only.
            groups.append(ClusterGroup(label=label, members=members[:GROUP_CAP] + hints[label][:GROUP_CAP],
                                       more=max(0, len(members) - GROUP_CAP)))
    return ProjectCluster(groups=groups, also_uses=sorted(also, key=order))


def build(memory_path: Path, project_id: str, *, tz_name: str | None, since: str | None = None,
          transcript_exists: Callable | None = None, now: datetime | None = None) -> ProjectTimeline | None:
    bank = _Bank(memory_path, tz_name, transcript_exists)
    root = bank.resolve(project_id)
    if root is None or bank.type_of(root) != "project" or not bank.live(root):
        return None
    tree, parent = _tree(bank, root)
    owner = bank.owner()
    reverse = bank.claims_naming(tree)
    neighbours = _neighbours(bank, tree, owner, reverse)
    commons = _commons(bank, neighbours)
    members = [m for m in neighbours if m not in commons]
    rows, core_ids = _candidates(bank, tree, owner, members, reverse)
    events = _events(bank, tree, owner)
    # §4.4: a derived moment steps aside for the event that cites its episode.
    suppressed = {e.episode for c, _ in events for e in c.evidence if e.is_span()}
    moments = _moments(bank, root, tree, owner, rows, suppressed, commons, core_ids)
    happenings = [_happening(bank, owner, c, page) for c, page in events if c.predicate == HAPPENED]
    milestones = _milestones(bank, tree)
    linked, pending_names = _event_members(bank, tree, owner, events)
    around = _merge_members(neighbours, linked)
    fm = bank.fm(root)
    created = _day(fm.get("created"))
    items = moments + happenings + _history(bank, tree)
    if created:
        items.append(TimelineItem(kind="created", id=f"c:{root}", day=created, project=root,
                                  text="Cicada started tracking this"))
    since_day = _day(since)
    if since_day:
        items = [i for i in items if i.day is None or i.day >= since_day]
    order = {"happening": 0, "moment": 1, "history": 2, "created": 3}
    items.sort(key=lambda i: (i.day is None, "" if i.day is None else _neg(i.day), order[i.kind], i.id))
    # Activity (2026-10-23): every day a claim about the project was said (the list's rule, R-PJB19 — a moment may now
    # be too thin to list, its day still counts), a happening's day, and every day an agent session ran in its
    # repository, consolidated or not.
    repo_days = _repo_days(bank, tree)
    moment_days = sorted({a.day for c, _, a in rows if c.id in core_ids and a.day}
                         | {h.day for h in happenings if h.day} | repo_days | _tied_days(bank, root))
    core = [c for c, _, _ in rows if c.id in core_ids] + [c for c, _ in events]
    done = [h for h in happenings if h.state == "done" and h.day]
    activity = _activity(bank, core)
    next_slug = project_state.next_slug([m.model_dump(by_alias=True) for m in milestones])
    targets = [m.target for m in milestones if m.target]
    days = [i.day for i in items if i.day]
    persons = project_sections.people(around, bank.type_of, bank.name, owner=owner)
    ref = ProjectRef(id=root, name=bank.name(root), parent=parent, children=tree[1:],
                     status=str(fm.get("status") or "active"), created=created, **_header(bank, root))
    from api.services import project_conversations, project_influences

    from api.services import project_calendars, project_pages

    calendars, calendar_events = project_calendars.build(bank, root, now=now)
    reasons, _ = project_conversations.tie_reasons(memory_path, root, tz_name=tz_name, bank=bank)
    tied_count = project_conversations.count(memory_path, root, tz_name=tz_name, bank=bank, reasons=reasons)
    pages, pages_total, page_counts = project_pages.build(bank, root, tree, around, _commons(bank, around), owner,
                                                          _member_fact)
    return ProjectTimeline(
        project=ref, tz_name=bank.tz_name,
        window=TimelineWindow(start=min([x for x in (created, *days) if x], default=None),
                              end=max([x for x in (*(a.day for a in activity), *targets) if x], default=None)),
        # `now` ignores `since`: "me today" is never cut by a history filter.
        now=ProjectNow(threads=_threads(bank, root, events),
                       next=next((m for m in milestones if m.slug == next_slug), None),
                       last=max(done, key=lambda h: (h.day, h.id)) if done else
                       max(moments, key=lambda m: (m.day or "", m.at or "", m.id), default=None)),
        pending=_pending(bank, tree), milestones=milestones, items=items, activity=activity,
        moment_days=moment_days, last_moment_day=moment_days[-1] if moment_days else None,
        last_repo_day=max(repo_days) if repo_days else None,
        median_gap_days=project_state.median_gap(moment_days),
        cluster=_cluster(bank, tree, around, _commons(bank, around), pending_names),
        conversations=_conversations(bank, core),
        partial=bank.partial,
        # Ruling 36 D4: where it came from, and the six sections every project shares.
        origin=project_birth.wire(memory_path, root, fm),
        sections=project_sections.build(memory_path, root, bank.body(root), items=items, milestones=milestones,
                                        persons=persons),
        people=persons,
        # Ruling 45: the side panel.
        influences=project_influences.build(bank, root, reverse), conversation_count=tied_count,
        knowledge=_knowledge(memory_path, fm),
        # Decisions 9 and 10 (2026-10-28): the pulse's weekly bars and Pages in this project.
        conversation_days=project_conversations.days(bank, reasons), pages=pages, pages_total=pages_total,
        page_counts=page_counts, calendars=calendars, events=calendar_events)


def now_next(memory_path: Path, project_id: str) -> tuple[dict | None, dict | None]:
    """`_state.md` v3's two cursor fields (G53, G141 §10.3) — pure functions of
    the claims; neither reads today (the file's `inputs_version` would not
    notice a day passing, so a today-dependent field would go stale silently).
    `now` is the newest open `ongoing` happening in the tree (PJ-3; absent
    before it); `next` the open planned milestone with the earliest target
    (`project_state.next_slug`, overdue or upcoming alike). A light path: one
    tree and its milestones — no moments, no cluster, no FTS."""
    bank = _Bank(memory_path, None)
    if bank.type_of(project_id) != "project" or not bank.live(project_id):
        return None, None
    tree, _ = _tree(bank, project_id)
    milestones = _milestones(bank, tree)
    slug = project_state.next_slug([m.model_dump(by_alias=True) for m in milestones])
    nxt = next(({"slug": m.slug, "name": m.name, "target": m.target} for m in milestones if m.slug == slug), None)
    return _now_thread(bank, tree), nxt


def _now_thread(bank: _Bank, tree: list[str]) -> dict | None:
    """`_state.md` v3's `now` (§10.3, R-PJB18): the newest open `ongoing`
    happening in the tree, its text clipped to 80 characters, and `verbatim`
    only when those are the person's own Log words — a remote primer then shows
    "a note of yours" without the `sources` scope (R-PJ23)."""
    threads = _threads(bank, tree[0], _events(bank, tree, bank.owner()), heard=False)
    if not threads:
        return None
    t = threads[0]
    row = {"claim": t.claim_id, "text": t.text[:80], "since": t.since}
    if t.verbatim:
        row["verbatim"] = True
    return row


def _payload_claim(payload: dict) -> Claim | None:
    """An FTS claim payload as a Claim thin enough for `_anchor` — the list
    never opens a member page (R-PJB19)."""
    cid = str(payload.get("id") or "")
    if not cid:
        return None
    ev = payload.get("evidence")
    return Claim(id=cid, text="", predicate=str(payload.get("predicate") or ""),
                 object=str(payload.get("object") or ""), valid_from=payload.get("valid_from"),
                 valid_to=payload.get("valid_to"), superseded_by=payload.get("superseded_by"),
                 evidence=[Evidence.from_dict(ev)] if isinstance(ev, dict) else [])


class _PayloadClaim:
    """An FTS claim payload as the list reads it: the fields `_open`, `is_event`, `_anchor_day` and `_convs` use, and
    nothing else. Slotted, ~0.6 KB against a full `Claim`'s ~3 KB — thousands live in `_PAYLOAD_CLAIMS` (review of
    #354). A payload carries one evidence span and no sessions, as `_payload_claim` always read it."""

    __slots__ = ("id", "predicate", "object", "object_kind", "valid_from", "valid_to", "superseded_by", "evidence")
    source_episodes: tuple = ()
    session_ids: tuple = ()
    session_id = None

    def __init__(self, c: Claim, object_kind: str | None):
        self.id, self.predicate, self.object, self.object_kind = c.id, c.predicate, c.object, object_kind
        self.valid_from, self.valid_to, self.superseded_by = c.valid_from, c.valid_to, c.superseded_by
        self.evidence = tuple(c.evidence)

    def all_session_ids(self) -> list[str]:
        return []


def _cached_payload_claim(payload: str) -> _PayloadClaim | None:
    """One payload's claim, or `None` for one that names none. Its `object_kind` is `None` for a row indexed before
    the payload carried it (no schema bump: such a row reads as it did, see `list_projects`)."""
    with _CLAIMS_LOCK:
        hit = _PAYLOAD_CLAIMS.get(payload, _MISS)
        if hit is not _MISS:
            _PAYLOAD_CLAIMS.move_to_end(payload)
            return hit
    try:
        data = json.loads(payload)
    except ValueError:
        data = None
    claim = _payload_claim(data) if isinstance(data, dict) else None
    hit = _PayloadClaim(claim, data.get("object_kind")) if claim is not None else None
    with _CLAIMS_LOCK:
        _PAYLOAD_CLAIMS[payload] = hit
        while len(_PAYLOAD_CLAIMS) > _PAYLOAD_CLAIMS_MAX:
            _PAYLOAD_CLAIMS.popitem(last=False)
    return hit


def _followup_counts(bank: _Bank) -> Counter:
    """Pending `followup` inbox items per entity (PJ-6; always empty before it)."""
    out: Counter = Counter()
    for f in bank_index.files(bank.path, "inbox"):
        fm = f.frontmatter or {}
        if fm.get("kind") == "followup" and str(fm.get("status") or "pending") == "pending":
            eid = str(fm.get("entity_id") or "")
            if eid:
                out[eid] += 1
    return out


def list_projects(memory_path: Path, *, tz_name: str | None, transcript_exists: Callable | None = None) -> ProjectsResponse:
    """:func:`_list_projects` under one listing per folder (speed 2026-10-29: its readers listed `entities/` and
    `episodes/` three times a call), remembered while everything it reads holds (:func:`_list_inputs`). A partial
    list (the word index still building) is never remembered, nor a list read with a caller's own transcript test."""
    with bank_index.shared_scans():
        key = _list_inputs(memory_path, tz_name) if transcript_exists is None else None
        if key is not None:
            with _EPOCH_LOCK:
                hit = _LISTS.get(str(memory_path))
            if hit is not None and hit[0] == key:
                return hit[1].model_copy(deep=True)
        out = _list_projects(memory_path, tz_name=tz_name, transcript_exists=transcript_exists)
    if key is not None and not out.partial:
        with _EPOCH_LOCK:
            _LISTS[str(memory_path)] = (key, out.model_copy(deep=True))
    return out


def owner_token(memory_path: Path) -> str:
    """Which page is the owner's when no page says ``owner: true``: ``owner_identity.resolve_observer`` reads the
    machine's ``owner.json`` (outside the bank, so no folder stamp sees it move). Its digest rides the list's key and
    the Projects ETags (review of #533) — never the id itself."""
    import hashlib

    try:
        from api.services import owner_identity

        oid = owner_identity.resolve_observer(Path(memory_path), None)
    except Exception:  # noqa: BLE001 — `_Bank.owner` reads the same and treats a failure as no owner
        oid = ""
    return hashlib.blake2b(str(oid).encode("utf-8"), digest_size=6).hexdigest()


#: bank -> (the list's inputs, the list). Process-local and disposable.
_LISTS: dict[str, tuple[tuple, ProjectsResponse]] = {}


def _list_inputs(memory_path: Path, tz_name: str | None) -> tuple:
    """Everything the list reads, as stamps: the zone and the code's shape, every page with its claims ledgers, every
    episode, the inbox (follow-ups), the provider groupings file, and the word index's files (the reverse layer:
    ``search_index.claim_rows``), and the owner page (:func:`owner_token`). The `/projects` ETag's own components,
    plus the index and the ledgers."""
    from api.services import graph_builder, inbox_inputs

    mp = Path(memory_path)
    return (tz_name or "UTC", PROJECT_SHAPE, owner_token(mp),
            bank_index.dir_fingerprint(mp / "entities"), bank_index.ledger_fingerprint(mp / "entities"),
            bank_index.dir_fingerprint(private_store.folder(mp)), graph_builder.inbox_stamp(mp),
            inbox_inputs.file_stamp(mp / "project_groupings.yaml"),
            *(inbox_inputs.file_stamp(mp / f"{search_index.DB_FILE}{suffix}") for suffix in ("", "-wal")))


def _list_projects(memory_path: Path, *, tz_name: str | None, transcript_exists: Callable | None = None) -> ProjectsResponse:
    """Every live project, lighter than the detail and honest about it
    (R-PJB19): each project page, the owner page and the FTS claim payloads
    whose object resolves to a tree page — never a member page. `partial`
    whenever the FTS index could not answer (the reverse layer is then the
    owner's alone).

    Fast after a change (2026-10-19, 700 projects on an 8k-page synthetic bank:
    5.2 s → ~0.25 s): every reverse row comes from `search_index.claim_rows`
    (kept per page, re-read only where the index moved), a payload's Claim and a
    page's one-liner are cached across requests, an episode's turn times are
    cached per episode stamp (`_turn_times`), and a claim's anchor day and
    conversations are worked out once per request (`_anchor_day`, `_convs`)."""
    bank = _Bank(memory_path, tz_name, transcript_exists)
    projects = [s for s in bank.stems if bank.type_of(s) == "project" and bank.live(s)]
    owner = bank.owner()
    owner_claims = bank.claims(owner) if owner and bank.live(owner) else []
    rows = search_index.claim_rows(bank.path) if projects else []
    partial = rows is None
    followups = _followup_counts(bank)
    # The owner page can carry thousands of claims: resolve each once per request and file it under the page it
    # names, as the payloads below are — reading it per project was O(projects × owner claims).
    owner_by_target: dict[str, list[int]] = {}
    for i, c in enumerate(owner_claims):
        if c.object_kind in _NODE and (target := bank.resolve(c.object)) is not None:
            owner_by_target.setdefault(target, []).append(i)
    owner_events = _owner_events(bank, owner) if owner and bank.live(owner) else []
    # Every indexed claim's object is resolved ONCE and, when it names a live
    # project, filed under it; a project then reads only its own tree's
    # buckets, in (page, fence) order. Scanning every payload per project was
    # O(projects × payloads) — ~600k conversions on R-PJB9's 2,500-page bench —
    # and a MATCH over every project's name ~0.6 s at 700 projects (2026-10-19).
    live_projects = set(projects)
    by_target: dict[str, list[int]] = {}
    refs: list[str] = []                 # two lists, not a pair per row: fewer objects for the GC to walk
    converted: list[Claim] = []
    resolved, resolve = bank._resolved, bank.resolve      # the memo inline: ~40k rows a read
    for ref, items in rows or ():
        for obj, payload in items:
            target = resolved.get(obj, _MISS)
            if target is _MISS:
                target = resolve(obj)
            if target not in live_projects:
                continue
            c = _cached_payload_claim(payload)
            if c is None:
                continue
            kind = c.object_kind
            if not _open(c) or is_value_predicate(c.predicate):
                continue
            target, alias = bank.reverse_target(obj)
            # Only a page-to-page claim names a project: a value, an inbox answer or a to-do whose words happen to be
            # a project's name is not about it. A row indexed before payloads carried the kind is read as before —
            # by id or name only, never by alias.
            if target is None or (kind not in _NODE if kind is not None else alias):
                continue
            by_target.setdefault(target, []).append(len(converted))
            refs.append(ref)
            converted.append(c)
    rows: list[ProjectRow] = []
    for root in projects:
        tree, parent = _tree(bank, root)
        targets = set(tree)
        claims: list[Claim] = []
        seen: set[str] = set()
        for page in tree:
            for c in bank.claims(page):
                if c.id not in seen:
                    seen.add(c.id)
                    claims.append(c)
        for i in sorted(i for t in tree for i in owner_by_target.get(t, ())):
            c = owner_claims[i]
            if c.id not in seen:
                seen.add(c.id)
                claims.append(c)
        for i in sorted(i for t in tree for i in by_target.get(t, ())):
            ref, c = refs[i], converted[i]
            if ref in targets or ref == owner or c.id in seen:
                continue
            seen.add(c.id)
            claims.append(c)
        events = _events(bank, tree, owner, owner_events)
        # An event's day is when it happened (`valid_from`), not the day of the
        # episode it cites — the detail's rule for `momentDays`, kept here so
        # list and detail agree (R-PJB19). A milestone is a plan, not activity.
        repo_days = _repo_days(bank, tree)
        days = sorted({d for c in claims if not is_event(c) and (d := _anchor_day(bank, c))}
                      | {d for c, _ in events if c.predicate == HAPPENED and (d := _day(c.valid_from))} | repo_days
                      | _tied_days(bank, root))
        milestones = _milestones(bank, tree)
        progress = project_state.progress([m.model_dump(by_alias=True) for m in milestones])
        shown = [m.model_copy(update={"chain": []}) for m in
                 sorted(milestones, key=lambda m: m.status != "planned")[:MILESTONES_IN_ROW]]
        fm = bank.fm(root)
        rows.append(ProjectRow(
            id=root, name=bank.name(root), parent=parent, children=tree[1:], **_header(bank, root),
            status=str(fm.get("status") or "active"), created=_day(fm.get("created")),
            origin=project_birth.recorded_kind(fm), planned=bool(milestones), last_moment_day=days[-1] if days else None,
            last_repo_day=max(repo_days) if repo_days else None,
            median_gap_days=project_state.median_gap(days),
            open_threads=_threads(bank, root, events)[:THREADS_IN_ROW], milestones=shown,
            # The row's bar starts at the window's first day — all the list shows of the density (the detail
            # carries the series); 40 % of the body at 700 projects (g141-4, 2026-10-19).
            progress=ProjectProgress(**progress), activity=_activity(bank, claims)[:1],
            followups=sum(followups.get(t, 0) for t in tree)))
    rows.sort(key=lambda r: (r.last_moment_day is None, _neg(r.last_moment_day) if r.last_moment_day else "", r.id))
    return ProjectsResponse(projects=rows, tz_name=bank.tz_name, partial=partial or bank.partial)
