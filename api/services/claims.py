"""In-page claim schema + the ` ```claims ` block parser/writer (M5a).

Per the D2 final-architecture ADDENDUM (2026-06-17, authoritative): the
**editable entity page is the source of truth**, and claims live *inside* it as
a fenced ` ```claims ` YAML list — a machine layer co-located with the
human-readable prose. The claim *index* (in ``vector_index.py``) is **derived**
by parsing these blocks; it is disposable and rebuilt from markdown.

This module is the foundation only (M5a): the schema + the in-page block
parser/writer. It is deliberately NOT wired into ``/ask``, MCP, or the Sleep
cycle yet — those are later milestones.

Block format (load-bearing for round-trip) — JSON Lines, one serialized :class:`Claim` per line (DECIDE-1, owner
2026-10-08):

    ```claims
    {"id": "clm_2026-05-05_009", "text": "Cicada's semantic index is built on sqlite-vec.", "subject": "cicada", ...}
    {"id": "clm_2026-05-05_010", ...}
    ```

Every writer renders a line with :func:`_jsonl_line` (``Claim.to_dict`` for a claim, the raw mapping for a raw
writer). The reader is dual (:func:`load_fence_payload`): a fence whose first non-blank line starts with ``{`` is JSON
Lines; anything else is the legacy YAML list the fence held before, read exactly as before. An empty claims list still
emits ``[]`` so the machine layer is visibly present and round-trips. All prose surrounding the fence is preserved
verbatim by :func:`write_claims`. Why: PyYAML builds every node in Python even on the C loader — ~150 µs a claim, 0.5 s
for a 3,500-claim page — against ~3 µs for a JSON line (benchmarks/scale). ``api.scripts.migrate_claims_jsonl``
converts a bank's legacy fences in one commit, only when the person runs it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

import yaml
from loguru import logger

# The fence label that marks the in-page machine claim block.
CLAIMS_FENCE_LANG = "claims"

# Matches a fenced ```claims ... ``` block (the language tag on the opening
# fence, then everything up to the closing fence). DOTALL so the body spans
# lines; non-greedy so we stop at the first closing fence.
# The libyaml scanner, the `markdown_parser._SAFE_LOADER` precedent: same
# SafeConstructor, same output as `safe_load`, only the scanner differs. G141
# PJ-1's bench (R-PJB9) measured a 4-claim page at ~7 ms in pure Python, so a
# project read that opens ~200 pages spent ~1.5 s in the scanner alone.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

_CLAIMS_BLOCK_RE = re.compile(
    r"^```claims[ \t]*\r?\n(?P<payload>.*?)^```[ \t]*\r?$\r?\n?",
    re.DOTALL | re.MULTILINE,
)

# G118 slice 1 — the evidence kinds, six since G140. `user`/`assistant` are
# spans into a conversation episode, attributed by the turn marker at or before
# the span (R4) or by the episode's declared `evidence_kind` (R-LS7); `speaker`
# (G134, R-N2 / R-LS7) is a meeting utterance by someone other than the owner,
# marked `speaker:<label>:`; `media` (G140 Q-R9) is what a video said — a watch
# record's cited excerpt, a timed `video [m:ss]:` line; `page` is a span into an
# entity page's prose (a saved link's stored description — link recon);
# `reasoning` is the contributor's own inference and carries no offsets. The set
# is closed on purpose: a viewer renders each kind differently, and G100's
# derived-span class, if it ever ships, will be a seventh value rather than a
# flag on one of these. Append-only: an older reader degrades an unknown kind to
# `reasoning`.
EVIDENCE_KINDS = ("user", "assistant", "page", "reasoning", "speaker", "media")


@dataclass
class Evidence:
    """WHERE a claim came from — offsets into stored text, never a copy (G118).

    ``episode`` is a source-document id (R3): ``ep_*`` resolves to
    ``episodes/<id>.md``; anything else to ``entities/<id>.md`` (a ``page``
    span cites the media entity that holds the description). ``start``/``end``
    are character offsets into that document's evidence text — the body as
    ``markdown_parser.parse`` returns it, with the ```claims fence stripped
    for an entity page (R1) — and ``hash`` is ``sha256[:12]`` of that text
    (R2) so a rewritten source reads as ``stale`` instead of mis-highlighting.
    A ``reasoning`` entry has ``start == end == -1``: the contributor cited
    itself, and nothing in the bank says it in so many words.
    """

    episode: str = ""
    start: int = -1
    end: int = -1
    kind: str = "reasoning"
    hash: str = ""

    def is_span(self) -> bool:
        return self.kind != "reasoning" and 0 <= self.start < self.end

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "Evidence":
        """Forgiving on purpose: provenance must never make a claim unparseable
        (a bad entry degrades to ``reasoning``; strict mode is for the block,
        not for one evidence row)."""
        data = dict(data or {}) if isinstance(data, dict) else {}
        kind = str(data.get("kind") or "reasoning")
        try:
            start = int(data.get("start", -1))
            end = int(data.get("end", -1))
        except (TypeError, ValueError):
            start, end = -1, -1
        if kind not in EVIDENCE_KINDS or kind == "reasoning" or start < 0 or end <= start:
            kind, start, end = "reasoning", -1, -1
        return cls(
            episode=str(data.get("episode") or ""),
            start=start,
            end=end,
            kind=kind,
            hash=str(data.get("hash") or ""),
        )


#: What a close is made of: a write to either voids ``Claim.closed_by_revision`` (G104, review 4 F3).
_CLOSE_FIELDS = frozenset({"valid_to", "superseded_by"})


@dataclass
class Claim:
    """A single perspectival, bi-temporal belief.

    ``(observer, context, subject)`` is the conceptual primary key. Defaults are
    chosen so a minimal ``Claim(id=..., text=...)`` is valid and represents the
    common "agent extracted a generally-valid explicit fact" case.
    """

    id: str
    text: str
    subject: str = ""
    predicate: str = ""
    object: str = ""
    object_kind: str = "node"  # node | literal
    observer: str = "agent"  # agent | rodrigo | external:<name>
    context: str = "general"  # engineering|family|...|cross|general (open)
    epistemic: str = "explicit"  # explicit|deductive|inductive|abductive
    source_trust: str = "agent_extracted"  # user_stated|agent_extracted|agent_reflected|external
    confidence: float = 0.5  # 0..1, ORTHOGONAL to source_trust
    valid_from: str | None = None  # true-in-world start (date string)
    valid_to: str | None = None  # None = currently valid; a date = closed
    superseded_by: str | None = None  # claim id that replaced this one
    supersedes: str | None = None  # claim id this one closed
    recorded_at: str | None = None  # learned-by-system date
    source_episodes: list[str] = field(default_factory=list)
    premises: list[str] = field(default_factory=list)  # claim-ids derived from
    authored_by: str | None = None  # → Cicada-Author trailer; or `user`
    origin: str | None = None  # G9 harness provenance: claude-code|codex|...
    # PR #20 review fix: the MCP session that wrote this claim (agentic_write's
    # SessionIdentity.session_id), stamped even when `source_episodes` is empty
    # — a direct `cicada_write_claim` against an EXISTING entity never touches
    # that entity's frontmatter `source_episodes`, so without this the write's
    # conversation is undiscoverable and the entity silently drops off that
    # conversation's `GET /conversations` row. `session_stats._group` reads it
    # as a fallback attribution path alongside `source_episodes`.
    #
    # `session_id` stays the FIRST-WRITER scalar (back-compat: every reader
    # written before the round-2 fix below only ever knew this field).
    session_id: str | None = None
    # PR #20 round-2 review fix: when a LATER conversation restates the same
    # fact, `claim_reconciler._reinforce` folds the incoming claim into this
    # one instead of opening a second claim — a scalar `session_id` can only
    # ever remember the first writer, so the later conversation's provenance
    # was silently dropped. `session_ids` is the additive, deduped list of
    # EVERY session that has written or reinforced this claim (first writer
    # included); `session_stats._group` reads this list, falling back to the
    # scalar `session_id` for claims written before this field existed.
    session_ids: list[str] = field(default_factory=list)
    # G85 §2 / Wave-1 1.1: the decay watermark. Decay must be charged exactly
    # once per elapsed interval, not re-charged from `recorded_at`/`valid_from`
    # on every Sleep run. `_decay_claims` measures `days_since` from
    # `max(recorded_at or valid_from, decayed_through)` and stamps this to
    # `today` every time it evaluates an unreferenced subject's claim — the
    # claim-engine mirror of the entity engine's `decayed_through` frontmatter.
    decayed_through: str | None = None
    # G118 slice 1 — evidence spans. Empty on every claim written before the
    # field existed (no backfill, R6); at least one entry on every claim
    # written since, `reasoning` when the writer had no source text.
    evidence: list[Evidence] = field(default_factory=list)
    # G140 Q-R6 (R3 P8) — a STATED end: the date the fact itself says it stops
    # being true ("exams this weekend" → the Sunday; "until Friday"). NOT
    # `valid_to`, which thirteen readers take to mean CLOSED — a future date
    # there would hide the fact the day it was written. `claim_expiry` copies
    # it into `valid_to` once it has passed. Omitted from the YAML when unset
    # (G118 R7's reason: re-rendering a page must never diff every legacy
    # claim for a field it lacks).
    expected_end: str | None = None
    # G141 §4.1 — event fields, omitted from the YAML when empty (R7's reason):
    # `status` is the state AS OF `valid_from` (a new state is a new claim,
    # R-PJ4); `target` a milestone's planned date (expiry never reads it);
    # `participants` `[{role, surface?, entity?, url?}]` over a closed role set;
    # `date_basis` how `valid_from` was decided (`when.resolve`).
    status: str | None = None
    target: str | None = None
    participants: list[dict] = field(default_factory=list)
    date_basis: str | None = None
    # Round 4 C2 (G49 lifted for harness writes, TODO ruling 11): the second a
    # claim was written through the MCP seam (stdio or remote),
    # `YYYY-MM-DDTHH:MM:SSZ`, beside the day-granular `recorded_at`. With the
    # first-writer `session_id` it is what `turn_authorship` joins to the
    # captured turn the write happened in; a reinforce moves neither (R4B-5).
    # Omitted from the YAML when unset (R7's reason).
    recorded_ts: str | None = None
    # G118 slice 3 (trigger traces): the harness's own id for the tool call that wrote this claim (Claude Code's
    # ``toolu_…``, sent as the call's ``_meta``), stamped beside ``recorded_ts`` by the same seam and by nothing else
    # (`write_trace.call_for`). The capture of that session maps it to the person turn that began the agent's turn
    # (`write_trace.resolve`); an id, never words. A reinforce moves it no more than ``recorded_ts``. Omitted when unset.
    call: str | None = None
    # G148 follow-up — a claim a Sleep prose rewrite dropped and `claim_recovery` put back AS HISTORY: the commit that
    # removed it and the writer that restored it. Such a claim is always closed. Omitted when unset (R7's reason).
    recovered_from: str | None = None
    recovered_by: str | None = None
    # G104 (review 4 F3, 2026-11-26): the conversation whose edit closed this claim — written only by the revision rules'
    # closes (`claim_reconciler._close_by_revision`, `episode_revision.settle`), after the close. It names THIS close:
    # any later write to ``valid_to`` or ``superseded_by`` (a reopen, a person's pick, an agent's, a merge's re-link)
    # drops it (:meth:`__setattr__`), and an open claim never carries it (:meth:`from_dict`). Read by
    # `claim_reconciler._edited_back` alone. Omitted when unset (R7's reason).
    closed_by_revision: str | None = None
    # G104 shape 3 (2026-12-06): the day the person's own answer to a question kept this claim over another (a pick in
    # the inbox, or "keep" / "update" on a divergence), written by `inbox_service` and by nothing else; never Sleep's
    # settle. The revision rules never replace or withdraw a claim that carries it (`revision_pairs.won_elsewhere`,
    # `claim_reconciler._place_claim`, `episode_revision.settle`): an edit of the conversation it came from asks
    # instead, or leaves it standing. Omitted when unset (R7's reason).
    picked: str | None = None
    # Owner 2026-10-09: the day its own age (proven silence, heard late) took it below the decay-question line — it
    # then fades quietly, never asked about, until restated (`decay_policy.FADED_BY_AGE_KEY`). Omitted when unset.
    faded_by_age: str | None = None
    # Owner 2026-10-16 (read on time): restatements said before its watermark and read late, ``[[day, confidence],
    # ...]``, waiting for the decay pass that places each on its day (`claim_reconciler._place_on_time`) — nothing is
    # charged mid-drain. Cleared by that pass; omitted when unset.
    read_late: list | None = None
    # Owner 2026-10-28 (#499): the person's own reaction on the turn this claim rests on, ``[{by, stance, kind,
    # episode, turn}]`` — ``turn`` the reacted turn's offset in that episode, the reaction's key in its
    # ``turn_extras``, so the reaction is the claim's evidence by turn id. It moved the confidence, never the observer.
    # Omitted when empty.
    reactions: list[dict] = field(default_factory=list)
    # ROR-129 (owner 2026-11-06): a fact has its own relevance apart from its page. ``decay_class`` is the fact's own
    # class (``evergreen|durable|active|volatile``), proposed by the extraction model in any language or set by the
    # person's "keep this fact"; ``class_by`` is ``model`` or ``user`` — a person's word is never replaced by a model's.
    # Both omitted when unset: a fact with none uses its page's class (`decay_policy.fact_multiplier`).
    decay_class: str | None = None
    class_by: str | None = None
    # G118 slice 4 (2026-12-07): why Sleep closed this claim, and who decided — ``decision_why``'s shape,
    # ``{why, by, at, rule?, engine?}``: the judging model's own one line (or an engine-free rule's sentence) and its model
    # id. The model's words, never the person's: no reader that settles, counts or extracts reads it. Written after the
    # close by the writer that closed it; like ``closed_by_revision`` it names THIS close, so a later write to
    # ``valid_to`` / ``superseded_by`` drops it, and an open claim never carries it. Omitted when unset (R7's reason).
    closed_why: dict | None = None
    # Ruling 105 amended (2026-12-21, `silence_close`): the day Sleep kept this value over another because the question went 30
    # days unanswered. Nobody confirmed it, so every reader says so (:func:`unsure_note`). Gone when the person says it again
    # (`claim_reconciler._reinforce`), picks or keeps it, or the claim closes. Omitted when unset (R7's reason).
    unsure: str | None = None
    # G132 bring-in (ruling 109): ``<bank id>/<old id>`` on a claim a second home brought in whose id this bank already
    # used, so it was re-minted ``clm_<day>_m<digest>``; the old id stays findable. Never changes; omitted when unset.
    merged_from: str | None = None

    def __setattr__(self, name: str, value: Any) -> None:
        # The mark describes the close it was written with: a write to the close voids it, whoever writes.
        if name in _CLOSE_FIELDS:
            for mark in ("closed_by_revision", "closed_why"):
                if self.__dict__.get(mark) is not None:
                    object.__setattr__(self, mark, None)
            if value and self.__dict__.get("unsure") is not None:
                object.__setattr__(self, "unsure", None)
        object.__setattr__(self, name, value)

    def all_session_ids(self) -> list[str]:
        """Every session that has written or reinforced this claim, deduped,
        order-preserving. Prefers ``session_ids``; a claim written before that
        field existed falls back to its scalar ``session_id`` alone.
        """
        out: list[str] = []
        seen: set[str] = set()
        for sid in [*(self.session_ids or []), self.session_id]:
            sid = (sid or "").strip()
            if sid and sid not in seen:
                seen.add(sid)
                out.append(sid)
        return out

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # R7: omit an empty evidence list so `write_claims` re-rendering a page
        # never diffs ~2,300 legacy claims for a field they do not have.
        if not data.get("evidence"):
            data.pop("evidence", None)
        # G140 Q-R6: same rule for a stated end — absent unless one was stated.
        if data.get("expected_end") is None:
            data.pop("expected_end", None)
        # G141 §4.1: the four event fields, absent on every non-event claim.
        for key in ("status", "target", "date_basis"):
            if data.get(key) is None:
                data.pop(key, None)
        # Cleaned on the way OUT too, so a writer that built the list by hand
        # can never put an unknown role or key into the fence.
        data["participants"] = clean_participants(data.get("participants"))
        if not data["participants"]:
            data.pop("participants", None)
        for key in ("recorded_ts", "call", "recovered_from", "recovered_by", "closed_by_revision", "picked",
                    "faded_by_age", "decay_class", "class_by", "closed_why", "unsure", "merged_from"):
            if data.get(key) is None:
                data.pop(key, None)
        if not data.get("read_late"):
            data.pop("read_late", None)
        data["reactions"] = clean_reactions(data.get("reactions"))
        if not data["reactions"]:
            data.pop("reactions", None)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Claim":
        data = dict(data or {})
        return cls(
            id=str(data.get("id", "")),
            text=str(data.get("text", "")),
            subject=str(data.get("subject", "") or ""),
            predicate=str(data.get("predicate", "") or ""),
            object=str(data.get("object", "") or ""),
            object_kind=str(data.get("object_kind", "node") or "node"),
            observer=str(data.get("observer", "agent") or "agent"),
            context=str(data.get("context", "general") or "general"),
            epistemic=str(data.get("epistemic", "explicit") or "explicit"),
            source_trust=str(data.get("source_trust", "agent_extracted") or "agent_extracted"),
            confidence=float(data.get("confidence", 0.5) if data.get("confidence") is not None else 0.5),
            valid_from=_opt_str(data.get("valid_from")),
            valid_to=_opt_str(data.get("valid_to")),
            superseded_by=_opt_str(data.get("superseded_by")),
            supersedes=_opt_str(data.get("supersedes")),
            recorded_at=_opt_str(data.get("recorded_at")),
            source_episodes=[str(e) for e in (data.get("source_episodes") or [])],
            premises=[str(p) for p in (data.get("premises") or [])],
            authored_by=_opt_str(data.get("authored_by")),
            origin=_opt_str(data.get("origin")),
            session_id=_opt_str(data.get("session_id")),
            session_ids=[str(s) for s in (data.get("session_ids") or []) if str(s).strip()],
            decayed_through=_opt_str(data.get("decayed_through")),
            evidence=[
                Evidence.from_dict(e) for e in (data.get("evidence") or []) if isinstance(e, dict)
            ],
            expected_end=_opt_str(data.get("expected_end")),
            status=_opt_str(data.get("status")),
            target=_opt_str(data.get("target")),
            participants=clean_participants(data.get("participants")),
            date_basis=_opt_str(data.get("date_basis")),
            recorded_ts=_opt_str(data.get("recorded_ts")),
            call=_opt_str(data.get("call")),
            recovered_from=_opt_str(data.get("recovered_from")),
            recovered_by=_opt_str(data.get("recovered_by")),
            # Only ever on a closed claim: one read open (a hand edit reopened it) carries no close to describe.
            closed_by_revision=(_opt_str(data.get("closed_by_revision"))
                                if _opt_str(data.get("valid_to")) or _opt_str(data.get("superseded_by")) else None),
            picked=_opt_str(data.get("picked")),
            closed_why=(_closed_why(data.get("closed_why"))
                        if _opt_str(data.get("valid_to")) or _opt_str(data.get("superseded_by")) else None),
            faded_by_age=_opt_str(data.get("faded_by_age")),
            decay_class=_fact_class_text(data.get("decay_class")),
            class_by=_class_by_text(data.get("class_by")),
            read_late=_read_late(data.get("read_late")),
            reactions=clean_reactions(data.get("reactions")),
            merged_from=_opt_str(data.get("merged_from")),
            unsure=(None if _opt_str(data.get("valid_to")) or _opt_str(data.get("superseded_by"))
                    else _opt_str(data.get("unsure"))),
        )


def _read_late(value: Any) -> list | None:
    """A claim's pending late restatements, ``[[day, confidence], ...]``; junk entries dropped, ``None`` when none."""
    out: list = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        day = str(item[0] or "").strip()[:10]
        try:
            conf = float(item[1])
        except (TypeError, ValueError):
            continue
        if len(day) == 10 and [day, conf] not in out:
            out.append([day, conf])
    return out or None


# G140 Q-R5 — the predicate of a withdrawal record. `cicada_retract_claim`
# closes the withdrawn claim and appends one of these beside it: the agent's
# reason as `text`, the withdrawn claim's id as `object`. It lives here, not in
# `agentic_write`, because every READER of a claims fence must drop it — and a
# reader should not import the write path to learn what to skip.
RETRACT_PREDICATE = "retracts"


def _field(claim, name: str):
    return claim.get(name) if isinstance(claim, Mapping) else getattr(claim, name, None)


def _day(raw) -> date | None:
    try:
        return date.fromisoformat(str(raw).strip()[:10])
    except ValueError:
        return None


def stated_end(claim) -> str | None:
    """A stated end (inclusive), shared with expiry; a milestone target is not one."""
    candidates = (_field(claim, "expected_end"),
                  _field(claim, "object") if _field(claim, "predicate") == "due" else None)
    for raw in candidates:
        end = _day(raw)
        if end is not None:
            return end.isoformat()
    return None


def current_day() -> date:
    """The machine-local day, matching claim writers and response caches."""
    return date.today()


def read_valid_to(claim) -> str | None:
    """Stored closure or an elapsed stated end, without changing markdown."""
    closed = _field(claim, "valid_to")
    if closed is not None:
        return closed
    end = stated_end(claim)
    return end if end and end < current_day().isoformat() else None


def is_current(claim, *, now: date | None = None) -> bool:
    """Current belief at the local day, for a Claim or derived metadata.

    Any valid_to is CLOSED, even a future date or a born-closed event. A
    successor also closes a marker-only legacy claim. Stated ends are inclusive;
    reads need not wait for the next Sleep expiry commit. Unknown dates keep
    the legacy open-claim behavior; this predicate never edits the page.
    An entry ``claim_recovery`` put back is history by its marker alone (G148),
    even if a hand edit cleared its ``valid_to``.
    """
    return in_window(current_window(claim), now=now)


#: What an agent is told beside a value silence kept.
UNSURE_NOTE = "unsure: the last of several values said, never confirmed by the person"


def unsure_note(claim) -> str:
    """:data:`UNSURE_NOTE` for a current claim (or its index payload) that carries the mark, else ``""``."""
    return UNSURE_NOTE if _field(claim, "unsure") and is_current(claim) else ""


def unsure_lines(claims) -> list[str]:
    """One line per unsure claim, for a door that quotes a page's prose, where the mark is not written."""
    return [f"- {_field(c, 'text')} ({UNSURE_NOTE})" for c in claims if unsure_note(c)]


def current_window(claim) -> tuple[bool, date | None, date | None]:
    """``(closed, began, end)``: what :func:`is_current` reads of a claim, so a caller that keeps it per page version
    (``graph_builder``) asks the same question on a later day without the claim (speed 2026-12-04)."""
    closed = bool(_field(claim, "valid_to") is not None or _field(claim, "superseded_by") or _field(claim, "recovered_by"))
    return closed, _day(_field(claim, "valid_from")), _day(stated_end(claim))


def in_window(window: tuple[bool, date | None, date | None], *, now: date | None = None) -> bool:
    """:func:`is_current` over a :func:`current_window`."""
    closed, began, end = window
    if closed:
        return False
    today = now or current_day()
    return (began is None or began <= today) and (end is None or today <= end)


def is_record(claim: Claim) -> bool:
    """Is ``claim`` a withdrawal record rather than a belief? (G140 Q-R5)

    A record is bookkeeping ABOUT a claim, never a belief of its own. Served
    as one, it read as a belief named with the agent's reason: a ``/search``
    claim hit under "Beliefs", and a struck-through "No longer current" row in
    an episode's citations (final review). Every surface that lists claims —
    MCP history, the claim endpoints, the search index, episode citations —
    filters through this one test, so a new surface has one thing to call.
    """
    return claim.predicate == RETRACT_PREDICATE


# G141 R-PJ1 — happenings and milestones are claims: they inherit observer,
# trust, G118 spans, sessions, supersede and withdrawal, the FTS index and the
# remote scopes instead of regrowing them. `status` is the state AS OF
# `valid_from`; a new state is a new claim (R-PJ4). Only `progress.py` writes
# these predicates (§5.1): `agentic_write.write_claim` refuses them and
# `claim_pipeline` relabels a stray Stage-1 label.
HAPPENED = "happened"
MILESTONE = "milestone"
EVENT_PREDICATES = frozenset({HAPPENED, MILESTONE})
EVENT_STATUSES = {HAPPENED: ("ongoing", "done", "dropped"), MILESTONE: ("planned", "done", "missed", "dropped")}
PARTICIPANT_ROLES = ("owner", "from", "with", "for", "about", "used", "document", "project")
PARTICIPANT_KEYS = ("role", "surface", "entity", "url")
DATE_BASES = ("stated", "turn", "episode", "person", "written")


#: A stated value (``entity_extractor`` ``values[]``, 2026-10-17): ``value-of-<attribute>`` with a literal object. One
#: value per attribute at a time — the predicate is single-valued by its own shape, never by a bank's vocabulary,
#: so a later value of the same thing closes the earlier one (``claim_reconciler``).
VALUE_PREFIX = "value-of-"
#: Words that name no attribute of their own ("NUMBER of restaurants tried" is "restaurants tried").
_VALUE_FILLER = frozenset("a an the of my our his her their its number count total amount current currently "
                          "latest new value".split())


def value_predicate(attribute: str) -> str:
    """``value-of-<slug>`` for a stated value's attribute, or ``""`` when it names nothing."""
    slug = re.sub(r"[^a-z0-9]+", "-", (attribute or "").strip().lower()).strip("-")
    if slug.startswith(VALUE_PREFIX):
        slug = slug[len(VALUE_PREFIX):]
    return f"{VALUE_PREFIX}{slug[:80].strip('-')}" if slug else ""


def is_value_predicate(predicate: str | None) -> bool:
    return (predicate or "").startswith(VALUE_PREFIX) and len(predicate) > len(VALUE_PREFIX)


def is_value_claim(claim) -> bool:
    """A stated value: a ``value-of-`` predicate on a literal object."""
    return getattr(claim, "object_kind", "") == "literal" and is_value_predicate(getattr(claim, "predicate", ""))


def value_key(predicate: str) -> frozenset[str]:
    """The words that identify a value's attribute, order and filler aside: ``value-of-number-of-korean-restaurants-
    tried`` and ``value-of-korean-restaurants-tried`` are one attribute. A light plural fold, like ``text_fold.stem``."""
    words = (predicate or "")[len(VALUE_PREFIX):].split("-") if is_value_predicate(predicate) else []
    out = set()
    for w in words:
        if not w or w in _VALUE_FILLER:
            continue
        for suffix in ("es", "s"):
            if len(w) > len(suffix) + 3 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        out.add(w)
    return frozenset(out)


def same_value_attribute(a: str, b: str) -> bool:
    """Two value predicates name one attribute: the same words, or one's words all inside the other's when the
    smaller names at least two ("5k personal best" and "personal best 5k time"). A one-word attribute matches
    only itself, so "age" never meets "dog age" — unless the seed declares both spellings one attribute
    (``predicates.value_attribute_group``: "latest release" and "released version", 2026-10-23)."""
    ka, kb = value_key(a), value_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    small, large = (ka, kb) if len(ka) <= len(kb) else (kb, ka)
    if len(small) >= 2 and small <= large:
        return True
    from api.services.predicates import value_attribute_group

    group = value_attribute_group(a)
    return group is not None and group == value_attribute_group(b)


def route_values_to_their_thing(incoming: list, existing_by_subject: dict[str, list]) -> list[tuple[str, str, str]]:
    """A stated value moves to the page of the thing it measures, when it names that thing and the page already holds
    the same attribute (G148, 2026-11-23). The extractor reads each conversation alone: "my half marathon goal is now
    1:45" lands on the person as "half marathon goal time", while the race's own page holds "goal finish time: under
    1:50" — two subjects, so the newer never closed the older (`benchmarks/consolidation` U2, 4 of 6 runs).

    For each incoming value claim, the words its attribute has beyond another page's open value attribute must all be
    words of that page's id, and what is left must be the same attribute (`same_value_attribute`). Exactly one page and
    one value may match, else nothing moves. The claim takes that page as subject and that value's predicate, so Stage
    3 replaces it there. Mutates ``incoming``; returns ``(claim id, from, to)`` for each move."""
    def words(slug: str) -> frozenset[str]:
        return value_key(VALUE_PREFIX + (slug or ""))

    moved: list[tuple[str, str, str]] = []
    for new in incoming:
        if not is_value_claim(new) or getattr(new, "valid_to", None) or getattr(new, "superseded_by", None):
            continue
        k_new = value_key(new.predicate)
        hits = []
        for subject, claims in existing_by_subject.items():
            if subject == new.subject:
                continue
            page_words = words(subject)
            for old in claims:
                if not is_value_claim(old) or old.valid_to or old.superseded_by:
                    continue
                k_old = value_key(old.predicate)
                extra = k_new - k_old
                rest = k_new - extra
                if (extra and extra <= page_words and len(rest) >= 1
                        and same_value_attribute(VALUE_PREFIX + "-".join(sorted(rest)), old.predicate)
                        and len(rest) >= min(2, len(k_old))):
                    hits.append((subject, old))
        if len({s for s, _ in hits}) == 1 and len(hits) == 1:
            subject, old = hits[0]
            moved.append((new.id, new.subject, subject))
            new.subject, new.predicate = subject, old.predicate
    return moved


def is_event(claim) -> bool:
    """The one test the history readers call (R-PJ3), like `is_record`. An
    event is NOT a record: it stays in FTS and in citations, where it reads as
    a dated happening — never as a belief that is "no longer current"."""
    return getattr(claim, "predicate", "") in EVENT_PREDICATES


PERSONS_WORDS_ORIGINS = frozenset({"companion_app", "clarification"})
#: ROR-95, ruling 64: what the person marked in a book, word for word, written only by `book_marks`. Its text is a
#: passage or the person's note, so it is gated like their own words and is never a belief, a citation or a conflict.
HIGHLIGHTED, NOTED = "highlighted", "noted"
MARK_ORIGIN = "book"


def is_mark(claim) -> bool:
    """A highlight or note `book_marks` wrote, by predicate AND origin: a model writing the same predicate is not one."""
    return (getattr(claim, "predicate", "") in (HIGHLIGHTED, NOTED)
            and (getattr(claim, "origin", None) or "") == MARK_ORIGIN)


def is_persons_words(claim) -> bool:
    """R-PJ23's one test: is this claim's `text` the person's own sentence?
    A Log entry (`companion_app`) and a follow-up answered in free text
    (`clarification`) both are, so a remote reader without `sources` is shown
    neither (G141 final review — the inbox note path had leaked). Over-hiding
    a "Still going" that restated an extractor's sentence is the safe side."""
    return (getattr(claim, "origin", None) or "") in PERSONS_WORDS_ORIGINS or is_mark(claim)


def event_cardinality(predicate: str) -> str | None:
    """R-PJ5: `multi` for the event predicates, in CODE — an existing bank's
    `_predicates.yaml` is stale and `build_cardinality_fn` reads only it. The
    one-head-per-slug rule lives in `claim_reconciler.reconcile_events`."""
    return "multi" if (predicate or "").strip().lower() in EVENT_PREDICATES else None


REACTION_STANCES = ("agree", "doubt")


def clean_reactions(raw) -> list[dict]:
    """A claim's ``reactions``, validated: the person's own, a known stance, an episode id and a turn offset."""
    out: list[dict] = []
    for item in raw if isinstance(raw, list) else ():
        if not isinstance(item, dict) or item.get("by") != "user" or item.get("stance") not in REACTION_STANCES:
            continue
        try:
            turn = int(item.get("turn"))
        except (TypeError, ValueError):
            continue
        episode = str(item.get("episode") or "")
        if turn < 0 or not episode.startswith("ep_"):
            continue
        entry = {"by": "user", "stance": item["stance"], "kind": str(item.get("kind") or "")[:16],
                 "episode": episode, "turn": turn}
        if entry not in out:
            out.append(entry)
    return out[:8]


def clean_participants(raw) -> list[dict]:
    """Forgiving, like `Evidence.from_dict`: an entry with an unknown role or no
    role is dropped, unknown keys are dropped, empty values are omitted — a
    hand-edited fence must never make its claim unparseable."""
    out: list[dict] = []
    for item in raw or []:
        if not isinstance(item, dict) or item.get("role") not in PARTICIPANT_ROLES:
            continue
        out.append({k: str(item[k]) for k in PARTICIPANT_KEYS if item.get(k) not in (None, "")})
    return out


_FACT_CLASSES = ("evergreen", "durable", "active", "volatile")


def _fact_class_text(value) -> str | None:
    """A fact's own class as stored, or ``None`` for anything outside the four (a bad value is dropped, never raised)."""
    text = str(value or "").strip().lower()
    return text if text in _FACT_CLASSES else None


def _class_by_text(value) -> str | None:
    text = str(value or "").strip().lower()
    return text if text in ("model", "user") else None


#: ROR-129: a fact below this reads as older on its page (dimmed, in an "older" fold). It is never closed or hidden.
FADED_BELOW = 0.2


def is_faded(claim: "Claim") -> bool:
    """A current fact that has faded to where its page folds it away (ROR-129). A kept or evergreen fact never is, and
    an event is dated history, not a belief that fades. Presentation only: Ask, recall and agents read it as before."""
    return (not is_event(claim) and claim.decay_class != "evergreen" and claim.confidence < FADED_BELOW)


def _closed_why(value: Any) -> dict | None:
    from api.services import decision_why

    return decision_why.read(value)


def _opt_str(value: Any) -> str | None:
    """Normalize an optional scalar to ``str`` or ``None`` (YAML may parse dates)."""
    if value is None:
        return None
    return str(value)


class MalformedClaimsBlockError(ValueError):
    """A ```claims block exists but cannot be parsed.

    Raised only by ``parse_claims(..., strict=True)``. Read-modify-write
    callers MUST use strict mode: with the lenient default, a corrupt block
    reads as "no claims" and the subsequent ``write_claims`` replaces the
    block wholesale — silently destroying every claim trapped in the
    unparseable YAML.
    """


#: What JSON leaves raw but a line splitter splits on (``str.splitlines``: NEL, LINE and PARAGRAPH SEPARATOR); JSON
#: already escapes every other one (all below U+0020). Escaped, a claim is always exactly one line of the page.
_LINE_BREAKERS = {"\u0085": "\\u0085", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def _jsonl_line(entry: Any) -> str:
    """One fence entry as one JSON line — the one encoder every claims writer uses. ``default=str`` turns a value a
    YAML fence decoded to a date into the string ``Claim.from_dict`` would have made of it (``_opt_str``)."""
    line = json.dumps(entry, ensure_ascii=False, default=str)
    for raw, escaped in _LINE_BREAKERS.items():
        line = line.replace(raw, escaped)
    return line


def is_jsonl_payload(payload: str) -> bool:
    """Is this fence payload JSON Lines (first non-blank line opens an object)? Else it is the legacy YAML list."""
    for line in (payload or "").split("\n"):
        stripped = line.strip()
        if stripped:
            return stripped.startswith("{")
    return False


def load_fence_payload(payload: str) -> Any:
    """The dual reader: a JSON Lines payload as the list of its decoded lines, a legacy one as YAML decodes it.
    Raises ``yaml.YAMLError`` or ``ValueError`` (a line that is not JSON) — the callers' "malformed" signal."""
    if is_jsonl_payload(payload):
        return [json.loads(line) for line in payload.split("\n") if line.strip()]
    return yaml.load(payload, Loader=_SAFE_LOADER)  # noqa: S506 — a SAFE loader


def parse_claims(body: str, *, strict: bool = False) -> list[Claim]:
    """Extract the claims from the ` ```claims ` block in ``body``.

    Returns ``[]`` when no block is present (legacy page). When the block is
    present but malformed: with ``strict=False`` (default, for read-only
    paths like the index rebuild) it is logged and degrades to ``[]``; with
    ``strict=True`` (required for every read-modify-write path) it raises
    :class:`MalformedClaimsBlockError` so the caller aborts instead of
    overwriting claims it could not read.
    """
    if not body:
        return []
    match = _CLAIMS_BLOCK_RE.search(body)
    if not match:
        return []
    payload = match.group("payload")
    try:
        loaded = load_fence_payload(payload)
    except (yaml.YAMLError, ValueError) as exc:
        if strict:
            raise MalformedClaimsBlockError(f"unreadable ```claims block: {exc}") from exc
        logger.warning(f"malformed ```claims block, ignoring: {exc}")
        return []
    if loaded is None:
        return []
    if not isinstance(loaded, list):
        if strict:
            raise MalformedClaimsBlockError(
                f"```claims block payload is not a YAML list (got {type(loaded).__name__})"
            )
        logger.warning(
            "```claims block payload is not a YAML list "
            f"(got {type(loaded).__name__}), ignoring"
        )
        return []
    claims: list[Claim] = []
    for item in loaded:
        if not isinstance(item, dict):
            if strict:
                raise MalformedClaimsBlockError(
                    f"```claims block entry is not a mapping (got {type(item).__name__})"
                )
            logger.warning("skipping non-mapping entry in ```claims block")
            continue
        try:
            claims.append(Claim.from_dict(item))
        except (TypeError, ValueError) as exc:
            # A field that fails conversion (e.g. a non-numeric `confidence`)
            # is just as malformed as a non-mapping entry: in strict mode a
            # read-modify-write caller must abort rather than have
            # `write_claims` silently drop this entry when it re-renders the
            # (now truncated) list it read.
            if strict:
                raise MalformedClaimsBlockError(
                    f"```claims block entry could not be parsed: {exc}"
                ) from exc
            logger.warning(f"skipping unparseable entry in ```claims block: {exc}")
    return claims


def _render_claims_block(claims: list[Claim]) -> str:
    """Render the fenced ```claims block for ``claims`` (no trailing newline): one JSON line per claim, ``[]`` when
    there is none."""
    lines = "\n".join(_jsonl_line(c.to_dict()) for c in claims) or "[]"
    return f"```{CLAIMS_FENCE_LANG}\n{lines}\n```"


def write_claims(body: str, claims: list[Claim]) -> str:
    """Insert/replace the ` ```claims ` block in ``body``, preserving all prose.

    If a block already exists it is replaced in place; otherwise the block is
    appended at the end. All other body content (the human-readable prose and
    sections) is preserved verbatim — this is load-bearing: the page stays an
    editable Wikipedia-like document and the claims block is the machine layer.

    Round-trip invariant: ``parse_claims(write_claims(body, claims)) == claims``.
    """
    block = _render_claims_block(claims)
    body = body or ""

    if _CLAIMS_BLOCK_RE.search(body):
        # Replace the FIRST block in place (preserving its position in the
        # prose), then strip any further stale ```claims fences so the page
        # ends with exactly one — a hand-edited / double-appended page must not
        # leave an orphan block behind. lambda avoids backreference
        # interpretation of the replacement string.
        replaced = _CLAIMS_BLOCK_RE.sub(lambda _m: block + "\n", body, count=1)
        # `count=1` above already consumed the first block; remove the rest.
        seen = {"first": False}

        def _strip_extra(_m: "re.Match[str]") -> str:
            if not seen["first"]:
                seen["first"] = True
                return _m.group(0)  # keep the one we just wrote
            return ""

        return _CLAIMS_BLOCK_RE.sub(_strip_extra, replaced)

    # Append, with a clean blank-line separator from existing prose.
    stripped = body.rstrip()
    if stripped:
        return f"{stripped}\n\n{block}\n"
    return f"{block}\n"


def strip_claims_block(body: str) -> str:
    """Return body with the ```claims fenced block removed (trailing ws trimmed)."""
    return _CLAIMS_BLOCK_RE.sub("", body or "").strip()


def claims_block_start(text: str) -> int | None:
    """Where the first real closed ```claims block starts in ``text`` (not a literal example inside another code
    fence, `served_prose`'s rule), or ``None``."""
    text = text or ""
    unfenced = _unfenced_line_starts(text)
    return next((m.start() for m in _CLAIMS_BLOCK_RE.finditer(text) if m.start() in unfenced), None)


# A Markdown code-fence line, as `section_provenance` reads one (up to three spaces, then ``` or ~~~ and an info string).
_ANY_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _unfenced_line_starts(body: str) -> set[int]:
    """Offsets of the lines that start outside every code fence — the only places a claims block can open.

    The same walk as `section_provenance._fragments`: a fence closes on a line of its own character, at least as long
    and with no info string. A ```claims line inside a ~~~~ block is that block's literal content, not a claims block.
    """
    starts: set[int] = set()
    fence = None
    offset = 0
    for raw in body.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        marker = _ANY_FENCE_RE.match(line)
        if fence is None:
            starts.add(offset)
            if marker:
                fence = marker[1]
        elif marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
            fence = None
        offset += len(raw)
    return starts


def served_prose(body: str):
    """The page's prose as `GET /entities/{id}` serves it, and the map from an offset in ``body`` to that text (F4).

    Every claims block is removed — but only a real one: a ```claims example inside another code fence is literal
    code and stays, as the section scanner keeps it (review r2 B1). Whatever describes positions in "the page body"
    for a client (`/provenance`'s ``pageBodyHash`` and section ``bodyRanges``) describes this text: one rule, here.
    The map returns ``None`` for an offset inside a removed block; an offset at a block's edge maps to where it was.
    """
    body = body or ""
    unfenced = _unfenced_line_starts(body)
    removed = [m.span() for m in _CLAIMS_BLOCK_RE.finditer(body) if m.start() in unfenced]
    parts, cursor = [], 0
    for start, end in removed:
        parts.append(body[cursor:start])
        cursor = end
    parts.append(body[cursor:])
    joined = "".join(parts)
    lead = len(joined) - len(joined.lstrip())
    served = joined.strip()

    def to_served(offset: int) -> int | None:
        shift = 0
        for start, end in removed:
            if offset <= start:
                break
            if offset < end:
                return None
            shift += end - start
        return min(max(offset - shift - lead, 0), len(served))

    return served, to_served


def preserve_claims_blocks(original: str, rewritten: str) -> str:
    """Reattach the authoritative fences unchanged after a prose-only rewrite.

    Keep raw closed fences (including unknown fields and malformed YAML), rather
    than parse/reserialize them. Unclosed fences are outside this helper.
    A synthesis response cannot author claims.
    """
    blocks = [match.group(0) for match in _CLAIMS_BLOCK_RE.finditer(original or "")]
    prose = strip_claims_block(rewritten)
    return "\n\n".join(part for part in (prose, *blocks) if part) + "\n"


def is_recovered_history(claim) -> bool:
    """Was this entry put back by ``claim_recovery`` (G148 follow-up)? Such an entry is the record of a belief a Sleep
    rewrite dropped, restored CLOSED — history, never a current belief. No writer reopens it, whatever it learned the id
    from (a decay verdict raised before the drop, a source sync's deterministic id): a fresh assertion is a new entry,
    and a "still true" verdict leaves it as it is. Every writer that clears ``valid_to`` asks this first (a test
    enforces it)."""
    return bool(getattr(claim, "recovered_by", None))


# G148 follow-up — what a writer that must not re-render a fence needs (`claim_recovery`): the fence's structure checked
# apart from its YAML, its raw entries, and an append that leaves every existing byte where it was.
_FENCE_OPEN_RE = re.compile(r"^```claims[ \t]*\r?$", re.MULTILINE)
FENCE_NONE, FENCE_OK, FENCE_UNREADABLE = "none", "ok", "unreadable"


def fence_state(body: str) -> str:
    """``none`` (no fence), ``ok`` (exactly one closed fence whose YAML strict parsing accepts) or ``unreadable``.

    ``parse_claims`` reads only the FIRST closed fence and answers ``[]`` for an unterminated one, so a page holding
    an unclosed or a second fence reads as having fewer claims than it does: such a page is ``unreadable`` here."""
    body = body or ""
    openings = len(_FENCE_OPEN_RE.findall(body))
    if openings == 0:
        return FENCE_NONE
    if openings != 1 or len(_CLAIMS_BLOCK_RE.findall(body)) != 1:
        return FENCE_UNREADABLE
    try:
        parse_claims(body, strict=True)
    except MalformedClaimsBlockError:
        return FENCE_UNREADABLE
    return FENCE_OK


_FENCE_CLOSE_RE = re.compile(r"^```[ \t]*\r?$", re.MULTILINE)


def loose_claim_entries(body: str) -> list[dict] | None:
    """Every entry in EVERY ```claims fence the page holds — each read from its opening to its closing fence, or to
    the next opening or the end of the page when it has none — as YAML decodes it (escapes, quoting and aliases
    resolved). For a reader that must know which ids an unreadable page still holds; never for a writer. ``None``
    when any fence's YAML will not load as a list of mappings: what that page holds cannot be known."""
    body = body or ""
    entries: list[dict] = []
    openings = list(_FENCE_OPEN_RE.finditer(body))
    for i, opening in enumerate(openings):
        start = opening.end() + 1
        limit = openings[i + 1].start() if i + 1 < len(openings) else len(body)
        close = _FENCE_CLOSE_RE.search(body, start, limit)
        payload = body[start:close.start() if close else limit]
        try:
            loaded = load_fence_payload(payload)
        except (yaml.YAMLError, ValueError):
            return None
        if loaded is None:
            continue
        if not isinstance(loaded, list) or not all(isinstance(e, dict) for e in loaded):
            return None
        entries.extend(dict(e) for e in loaded)
    return entries


def raw_claim_entries(body: str) -> list[dict]:
    """The fence's entries as the YAML holds them — unknown fields and key order kept, no defaults added. ``[]``
    without a fence; :class:`MalformedClaimsBlockError` unless :func:`fence_state` is ``none`` or ``ok``."""
    state = fence_state(body)
    if state == FENCE_NONE:
        return []
    if state != FENCE_OK:
        raise MalformedClaimsBlockError("the ```claims fence is unterminated, repeated or unparseable")
    loaded = load_fence_payload(_CLAIMS_BLOCK_RE.search(body).group("payload"))
    return [dict(entry) for entry in loaded or []]


def append_claim_entries(document: str, entries: list[dict]) -> str:
    """Append raw entries to the one fence without re-rendering the entries already there (their bytes, unknown
    fields included, are kept), or add a fence after the prose when there is none. Works on a whole page document.
    The new entries take the fence's own form: JSON lines (:func:`_jsonl_line`) for a JSON Lines fence or a new one,
    the legacy YAML list for a fence ``migrate_claims_jsonl`` has not converted yet — re-rendering it to append would
    break the promise this function exists for. Raises :class:`MalformedClaimsBlockError` when the result would not
    read back as exactly the old entries followed by ``entries`` (an unreadable fence, a flow-style or oddly indented
    list)."""
    if not entries:
        return document
    before = raw_claim_entries(document)
    match = _CLAIMS_BLOCK_RE.search(document)
    legacy = match is not None and match.group("payload").strip() not in ("", "[]") \
        and not is_jsonl_payload(match.group("payload"))
    if legacy:
        rendered = yaml.dump(entries, default_flow_style=False, sort_keys=False, allow_unicode=True).strip()
    else:
        rendered = "\n".join(_jsonl_line(e) for e in entries)
    if match is None:
        stripped = document.rstrip()
        out = f"{stripped}\n\n```{CLAIMS_FENCE_LANG}\n{rendered}\n```\n" if stripped else \
            f"```{CLAIMS_FENCE_LANG}\n{rendered}\n```\n"
    else:
        payload = match.group("payload")
        if payload.strip() in ("", "[]"):
            payload = ""
        elif not payload.endswith("\n"):
            payload += "\n"
        out = document[:match.start("payload")] + payload + rendered + "\n" + document[match.end("payload"):]
    if _as_read(raw_claim_entries(out)) != _as_read([*before, *entries]):
        raise MalformedClaimsBlockError("appending would change the entries already in the fence")
    return out


def _as_read(entries: list) -> list:
    """Entries as a JSON line reads them back (a YAML date becomes the string ``Claim.from_dict`` makes of it)."""
    return [json.loads(_jsonl_line(e)) for e in entries]
