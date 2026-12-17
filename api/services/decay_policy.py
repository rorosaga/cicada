"""G66 — the ONE decay resolver.

Before this module, ``decay_rate`` was a hardcoded per-writer float (0.05 in
extraction, 0.03 in media ingest, 0.02 for skills) that no agent reasoned about
and no user could change. Now every writer asks here, both decay engines read
here, and the user can override the answer.

The vocabulary lives in ``api.models.schemas`` (``DecayClass``,
``DECAY_CLASS_RATES``, ``CLAIM_DECAY_MULTIPLIERS``); this module owns the
*policy*: precedence, legacy inference, per-writer defaults, and the Stage-1
rail.

Precedence in :func:`resolve`:

1. An explicit, parseable ``decay_class:`` in frontmatter wins.
2. Otherwise infer from ``type``: ``media`` -> evergreen, ``skill`` -> durable,
   everything else -> active (legacy pages keep working untouched).
3. The rate is the class's mapped rate, EXCEPT that an explicit numeric
   ``decay_rate:`` that differs from the map wins for the three decaying classes
   (the class stays as the human-readable label). ``evergreen`` pins its rate to
   ``0.0`` unconditionally: the class contract is "never fades", and returning a
   nonzero rate for it would make any future consumer of ``resolve()`` wrong.

``decay_rate = 0.0`` is mechanically safe everywhere in the codebase: nothing
divides by it, ``exp(0) == 1``, and a 0-rate entity never decay-nudges or
archives via the entity engine.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, NamedTuple

from api.models.schemas import (
    AGENT_PRODUCIBLE_DECAY_CLASSES,
    CLAIM_DECAY_MULTIPLIERS,
    DECAY_CLASS_RATES,
    DecayClass,
)
from api.services import decay_tuning, episode_ids, markdown_parser

# The historical extraction default, kept as the fallback for a page whose
# frontmatter carries neither a class nor a usable numeric rate.
DEFAULT_RATE = 0.05

# Writer "source" tags whose output is an ARTIFACT of the outside world rather
# than a belief about the user's life. Anything captured through these paths is
# evergreen: a saved bookmark does not become less true by going unmentioned.
INGEST_SOURCES = frozenset({"media", "bookmark", "rss", "pdf", "ingest"})


def coerce(value) -> DecayClass | None:
    """Parse any frontmatter / LLM value into a ``DecayClass``, else ``None``.

    Tolerant by design: an unknown or malformed value is DROPPED (never raised,
    never guessed at), so a bad extraction can't corrupt a page.
    """
    if isinstance(value, DecayClass):
        return value
    if not isinstance(value, str):
        return None
    try:
        return DecayClass(value.strip().lower())
    except ValueError:
        return None


#: Kinds of page that stand for someone or something the person has an ongoing relation with. Their class is not "how
#: long until a fact about them changes": a sister who is moving flats, a friend just promoted, an employer the person
#: has just joined, a project in its busy month are each a fact in motion, and that fact is a claim (a value, a
#: relationship) with its own dates and its own closing. Stage 1 proposed `volatile` for exactly these in the
#: benchmark runs (2026-11-23), so the employer, the sister, a colleague of three meetings and the main work project
#: faded faster than a programming language and could be archived within six weeks of silence. `volatile` stays for a
#: thing that is itself short-lived: an event, a trip, an application, an errand, a decision still being made (the
#: concept, tool and location kinds). `project` is held at the extraction's own word: a page Sleep writes for one is a
#: `concept` that remembers it was proposed as a project (ruling 56), and the rail reads the word the model gave.
ENDURING_TYPES = frozenset({"person", "company", "project"})


def agent_class(value, entity_type: str | None = None) -> DecayClass | None:
    """The Stage-1 rail: coerce, then refuse ``evergreen``, and refuse ``volatile`` for a kind of page that stands for
    someone or something the person keeps a relation with (:data:`ENDURING_TYPES`; ``entity_type`` omitted: no such check).

    Stage-1 extraction may propose ``durable|active|volatile`` only. Anything
    else — including ``evergreen`` — is silently dropped so the caller falls back
    to its own default.
    """
    cls = coerce(value)
    if cls is None or cls not in AGENT_PRODUCIBLE_DECAY_CLASSES:
        return None
    if cls is DecayClass.volatile and str(entity_type or "").strip().lower() in ENDURING_TYPES:
        return None
    return cls


def fact_class_proposal(value) -> DecayClass | None:
    """What the extraction model may propose for ONE FACT (ROR-129, owner 2026-11-06: "sleep consolidation should be
    able to say if something is evergreen"): any of the four, in any language — the model reads the meaning, no word
    list does. A page keeps the rail (:func:`agent_class`: never evergreen); a fact's evergreen is undoable by the
    person (``class_by: user`` outranks it) and never holds its page up."""
    return coerce(value)


def fact_class(claim_class, class_by, page_class: DecayClass, page_type: str | None) -> DecayClass | None:
    """The class one fact fades by, or ``None`` when it never fades.

    * a ``media`` page's facts are artifacts: they never fade, whatever the fact says;
    * the fact's own class (the person's keep, else the model's proposal) wins on any other page;
    * a fact with none uses its page's class, and an evergreen page that is not media lends ``active``: the page
      never fades, asks or archives, its facts do not inherit that;
    * **except a fact nobody has read for a class** (``class_by`` unset: written before ruling 94, or by a writer that
      proposes no class) on an evergreen page: it keeps not fading, as before, until the extraction model or the
      one-time class read (`fact_class_pass`) has looked at it. Lending it ``active`` unread would fade who someone's
      sibling is with the rest (measured: 10 of 24 identity facts under 0.2 at the first charge).

    ``None`` means evergreen."""
    if (page_type or "").strip().lower() == "media":
        return None
    own = coerce(claim_class)
    cls = own or page_class
    if cls is DecayClass.evergreen:
        if own is DecayClass.evergreen or not class_by:
            return None
        return DecayClass.active
    return cls


def fact_multiplier(claim_class, class_by, page_class: DecayClass, page_type: str | None) -> float:
    """The claim engine's class multiplier for one fact (0.0: never fades). See :func:`fact_class`."""
    cls = fact_class(claim_class, class_by, page_class, page_type)
    return 0.0 if cls is None else claim_multiplier(cls)


def rate_for(cls: DecayClass) -> float:
    return DECAY_CLASS_RATES[cls]


def claim_multiplier(cls: DecayClass) -> float:
    return CLAIM_DECAY_MULTIPLIERS[cls]


def frontmatter_fields(cls: DecayClass) -> dict:
    """The two frontmatter keys a writer should stamp for ``cls``."""
    return {"decay_class": cls.value, "decay_rate": rate_for(cls)}


def _legacy_class(entity_type: str | None) -> DecayClass:
    t = (entity_type or "").strip().lower()
    if t == "media":
        return DecayClass.evergreen
    if t == "skill":
        return DecayClass.durable
    return DecayClass.active


def resolve(fm: dict) -> tuple[DecayClass, float]:
    """``(class, per-week rate)`` for one entity's frontmatter. Never raises."""
    fm = fm or {}
    cls = coerce(fm.get("decay_class")) or _legacy_class(fm.get("type"))
    if cls is DecayClass.evergreen:
        return cls, 0.0

    try:
        explicit = float(fm["decay_rate"])
    except (KeyError, TypeError, ValueError):
        explicit = None

    if explicit is None:
        # No usable numeric: an inferred `active` keeps the historical default,
        # an inferred/explicit durable|volatile takes its mapped rate.
        return cls, rate_for(cls) if cls is not DecayClass.active else DEFAULT_RATE
    return cls, max(0.0, explicit)



# --------------------------------------------------------------------------- #
# G147 — spacing: how often a page came up sets how fast its silence counts
# --------------------------------------------------------------------------- #

# Before G147 the weekly rate was flat per class from the last reference, so a
# page mentioned in fifty separate conversations faded exactly as fast as one
# mentioned twice — while CLAUDE.md promised decay "proportional to how
# frequently it used to be referenced". Frequency is counted in DISTINCT ISO
# WEEKS (plan R-FD2): fifty mentions in one afternoon are one burst, twelve
# weeks of mentions are twelve spaced reviews. The curve is plan R-FD1:
# f(12) ≈ 0.40, f(52) ≈ 0.30, the floor only near 148 weeks, so spacing keeps
# paying across a bank's whole realistic life.
SPACING_ALPHA = 0.6
SPACING_FLOOR = 0.25
# A mis-set env var must never freeze decay: a floor of 0 would make every
# well-mentioned page effectively evergreen — the class the anti-pollution
# rail reserves for ingest writers and the person, one page at a time.
_ALPHA_MAX = 5.0
_FLOOR_MIN = 0.05

# The decay question's "keep" answer is the person's own act: it counts as a
# week the page came up (plan R-FD3). Dates, deduped, capped at a year of
# weekly keeps; written only by `inbox_service._resolve_decay`.
KEPT_ON_KEY = "kept_on"
KEPT_ON_CAP = 52


class EffectiveDecay(NamedTuple):
    """The pace Sleep charges one page, and every factor that made it (G147).

    ONE spelling of ``base x f(w) x pace`` (plan R-FD11): the Stage-3 pass
    charges ``rate`` and ``GET /entities/{id}`` serves it, so the card can never
    describe a pace the pass does not charge.
    """

    decay_class: DecayClass
    base_rate: float        # the class's rate, or the page's explicit `decay_rate:` (G66)
    mention_weeks: int      # distinct ISO weeks it came up in (+1 for any unparseable id)
    stability: float        # f(mention_weeks)
    type_multiplier: float  # the per-type pace the person approved (1.0 = none)
    rate: float             # base x stability x type_multiplier; 0.0 for evergreen


def _as_list(value) -> list:
    """A frontmatter list, tolerant of a hand-edited scalar: ``ep_x`` is one id,
    never iterated character by character."""
    if value is None:
        return []
    if isinstance(value, (str, bytes, date)):
        return [value]
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return []


def _week_of(value) -> str | None:
    """``YYYY-Www`` — the ISO 8601 week of a date-ish value, else ``None``.

    ISO weeks, so the boundary is the calendar's (Dec 29 can open next year's
    W01), not a 7-day bucket from an arbitrary epoch. ``str()`` of a ``date``
    or ``datetime`` starts with its ISO day, which is all this reads.
    """
    try:
        day = date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def mention_weeks(episode_refs, kept_on=(), *, untimed=frozenset()) -> int:
    """Distinct ISO weeks among episode ids (``ep_<date>_<n>``, G114) and kept dates.

    An id that does not parse — a legacy stem, an impossible date — is still a
    mention: all of them together count ONCE as an unknown week (R-FD2), so a
    legacy page gets bounded credit, never zero and never one week per id.
    An id in ``untimed`` (a memory export entry, ``episode_time``) is no week at
    all: its date is the summary's, not a mention's.
    """
    weeks: set[str] = set()
    unknown = False
    for ref in _as_list(episode_refs):
        stem = str(ref or "").strip()
        if not stem or stem in untimed:
            continue
        parsed = episode_ids.parse_episode_id(stem)
        week = _week_of(parsed[0]) if parsed else None
        if week is None:
            unknown = True
        else:
            weeks.add(week)
    for day in _as_list(kept_on):
        week = _week_of(day)
        if week is not None:
            weeks.add(week)
    return len(weeks) + (1 if unknown else 0)


def stability(weeks: int, *, alpha: float = SPACING_ALPHA, floor: float = SPACING_FLOOR) -> float:
    """``f(w) = max(floor, 1 / (1 + alpha·ln w))``; ``1.0`` for ``w <= 1`` — a page
    heard in one week (or never dated) decays exactly as it did before G147."""
    if weeks <= 1:
        return 1.0
    return max(floor, 1.0 / (1.0 + alpha * math.log(weeks)))


def spacing_params(settings) -> tuple[float, float]:
    """``(alpha, floor)`` from ``Settings``, clamped (R-FD1).

    Only a real number is read: a test double without the fields, or a mock
    whose attributes are not numbers, gets the ruled defaults.
    """

    def _number(name: str, default: float) -> float:
        value = getattr(settings, name, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return default
        return float(value)

    alpha = min(_ALPHA_MAX, max(0.0, _number("decay_spacing_alpha", SPACING_ALPHA)))
    floor = min(1.0, max(_FLOOR_MIN, _number("decay_spacing_floor", SPACING_FLOOR)))
    return alpha, floor


def entity_type(fm: dict) -> str:
    """The key a per-type pace is filed under — the page's ``type``, ``concept``
    when absent (the default `GET /entities/{id}` has always served)."""
    return str((fm or {}).get("type") or "concept").strip().lower()


def kept_dates(fm: dict) -> list[str]:
    """The page's ``kept_on:`` as ISO days, deduped, junk dropped."""
    out: list[str] = []
    for value in _as_list((fm or {}).get(KEPT_ON_KEY)):
        day = str(value).strip()[:10]
        if _week_of(day) is not None and day not in out:
            out.append(day)
    return out


def record_keep(fm: dict, today: str) -> list[str]:
    """``kept_on`` after one more "keep" today — idempotent within a day, capped."""
    kept = kept_dates(fm)
    if today not in kept:
        kept.append(today)
    return kept[-KEPT_ON_CAP:]


def merged_keeps(winner_fm: dict, loser_fm: dict) -> list[str]:
    """``kept_on`` for a page that absorbed another (a merge): both pages' keep days, deduped, oldest first, the newest
    ``KEPT_ON_CAP`` kept. A keep is the person's verdict on the thing, not on one of its two pages; before 2026-10-21 a
    merge carried ``source_episodes`` but dropped the absorbed page's keeps, so a page the person had kept faded at the
    pace of one they never answered for (G147)."""
    return sorted(set(kept_dates(winner_fm)) | set(kept_dates(loser_fm)))[-KEPT_ON_CAP:]


def effective(
    fm: dict,
    *,
    alpha: float = SPACING_ALPHA,
    floor: float = SPACING_FLOOR,
    tuning: dict[str, float] | None = None,
    untimed=frozenset(),
) -> EffectiveDecay:
    """``base x f(w) x pace`` for one page's frontmatter. Never raises.
    ``untimed``: the bank's memory-export episode ids (``episode_time.untimed_ids``)."""
    fm = fm or {}
    cls, base = resolve(fm)
    weeks = mention_weeks(fm.get("source_episodes"), kept_dates(fm), untimed=untimed)
    factor = stability(weeks, alpha=alpha, floor=floor)
    pace = float((tuning or {}).get(entity_type(fm), 1.0))
    rate = 0.0 if cls is DecayClass.evergreen else base * factor * pace
    return EffectiveDecay(cls, base, weeks, factor, pace, rate)


def default_class_for(entity_type: str | None, source: str = "extraction") -> DecayClass:
    """The class a WRITER should stamp on a page it is creating.

    ``volatile`` is never a default — it is assigned only when Stage-1
    explicitly says so, or when the user picks it.
    """
    if (source or "").strip().lower() in INGEST_SOURCES:
        return DecayClass.evergreen
    return _legacy_class(entity_type)


class SubjectDecay(NamedTuple):
    """What the claim engine needs about a claim's SUBJECT page (G147, R-FD13)."""

    decay_class: DecayClass
    entity_type: str
    kept_on: tuple[str, ...]
    type_multiplier: float


# An unknown or unreadable subject: the neutral 1.0 class multiplier, no keeps,
# no pace — a page-less subject decays exactly as it did before G66 and G147.
NEUTRAL_SUBJECT = SubjectDecay(DecayClass.active, "", (), 1.0)


def subject_lookup(memory_path, *, tuning: dict[str, float] | None = None) -> Callable[[str], SubjectDecay]:
    """A memoised ``entity_id -> SubjectDecay`` reader for one bank.

    One parse per subject yields the class (G66), the type (the key of the
    per-type pace, R-FD5) and the page's kept weeks (R-FD3), so the claim
    engine never walks the same files twice. ``tuning=None`` reads the bank's
    ``_decay_tuning.yaml`` lazily, on the first page found — an MCP write, whose
    one subject is always referenced, never reads it.
    """
    entities_dir = Path(memory_path) / "entities"
    cache: dict[str, SubjectDecay] = {}
    pace: list[dict[str, float]] = [] if tuning is None else [dict(tuning)]

    def pace_for(etype: str) -> float:
        if not pace:
            pace.append(decay_tuning.load(memory_path))
        return float(pace[0].get(etype, 1.0))

    def lookup(entity_id: str) -> SubjectDecay:
        eid = str(entity_id or "")
        if eid in cache:
            return cache[eid]
        found = NEUTRAL_SUBJECT
        filepath = entities_dir / f"{eid}.md"
        if eid and filepath.exists():
            try:
                fm = markdown_parser.parse(filepath).frontmatter or {}
                etype = entity_type(fm)
                found = SubjectDecay(resolve(fm)[0], etype, tuple(kept_dates(fm)), pace_for(etype))
            except Exception:
                found = NEUTRAL_SUBJECT
        cache[eid] = found
        return found

    return lookup


def class_lookup(memory_path) -> Callable[[str], DecayClass]:
    """A memoised ``entity_id -> DecayClass`` reader for one bank.

    Injected into the claim engine so it can weight a claim by its SUBJECT's
    class without the reconciler growing a filesystem dependency. Unknown /
    unreadable ids resolve to ``DecayClass.active`` (the neutral 1.0
    multiplier). Since G147 it is :func:`subject_lookup`'s class column; the
    empty ``tuning`` means a class-only caller never reads the pace file.
    """
    subject = subject_lookup(memory_path, tuning={})
    return lambda entity_id: subject(entity_id).decay_class


def claim_mention_weeks(claim, kept_on=(), *, untimed=frozenset()) -> int:
    """Distinct ISO weeks a claim was stated or restated in (R-FD4): its
    ``source_episodes`` and the ``ep_*`` documents its evidence cites (a ``page``
    span cites an entity, not a conversation), plus the subject's kept weeks.
    Session ids carry no date and ``recorded_at`` moves on every restatement,
    so neither counts. Duck-typed on ``Claim`` to keep this module import-light.
    """
    refs = list(getattr(claim, "source_episodes", None) or [])
    for ev in getattr(claim, "evidence", None) or []:
        doc = str(getattr(ev, "episode", "") or "")
        if doc.startswith("ep_"):
            refs.append(doc)
    return mention_weeks(refs, kept_on, untimed=untimed)


# --------------------------------------------------------------------------- #
# Age counts from when it was said (owner ruling 2026-10-09, amends G170)
# --------------------------------------------------------------------------- #

# A page or claim fades from the day it was last SAID, not the day Cicada read it. Two kinds of silence:
#
# * proven silence — from the last mention to the day Cicada read that mention (a page's `learned_on`, a claim's
#   `recorded_at`). The run that read it read everything waiting, so that gap is the person's, never an outage:
#   charged in full, once, by the decay pass of the run that read it;
# * live silence — everything after that day. TODO ruling 1 unchanged: at most `cap_days` per pass, the watermark
#   advancing only by what was charged, so a gap between runs is worked off over several passes.

#: A mention read more than this many days after it was said was heard late (an import, not a live conversation):
#: what it fades into is the age of the record, not a change the person is asked about.
HEARD_LATE_DAYS = 7


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value).strip()[:10]) if value else None
    except ValueError:
        return None


class Silence(NamedTuple):
    """What one decay pass charges a page or claim, in days, and the watermark it leaves."""

    proven_days: int   # last said -> the day Cicada read it, charged in full
    live_days: int     # after that, at most the per-pass cap (ruling 1)
    watermark: date    # the new `decayed_through`

    @property
    def days(self) -> int:
        return self.proven_days + self.live_days


def silence(said, charged_through, learned, today: date, cap_days: int) -> Silence | None:
    """The silence one pass charges. ``said``: the last mention's day; ``charged_through``: the watermark
    (``decayed_through``); ``learned``: the day Cicada read the last mention. ``None`` when neither ``said`` nor
    ``charged_through`` is a date (the caller keeps its own fallback).

    The baseline is the later of ``said`` and ``charged_through``. Proven silence runs from it to ``learned`` (never
    past ``today``); live silence from there, capped. ``cap_days=0`` charges proven silence only — for a page or
    claim this very pass read, whose live clock starts now."""
    baseline = max([d for d in (_day(said), _day(charged_through)) if d is not None], default=None)
    if baseline is None:
        return None
    start = baseline
    proven = 0
    read_on = _day(learned)
    if read_on is not None and read_on > baseline:
        start = min(read_on, today)
        proven = max(0, (start - baseline).days)
    live = min(max(0, (today - start).days), max(0, int(cap_days)))
    return Silence(proven, live, min(today, start + timedelta(days=live)))


def heard_late(said, learned) -> bool:
    """True when the last mention was read more than :data:`HEARD_LATE_DAYS` after it was said — it came from an
    import, so its fading asks the person nothing (an archived page stays findable; recall ranks it last)."""
    s, r = _day(said), _day(learned)
    return s is not None and r is not None and (r - s).days > HEARD_LATE_DAYS


def latest_said(episode_refs, *, untimed=frozenset()) -> str | None:
    """The latest day among dated episode ids (``ep_<date>_<n>``) — when a claim was last said. A memory export
    entry (``untimed``) and an id without a date say nothing about when."""
    days = []
    for ref in _as_list(episode_refs):
        stem = str(ref or "").strip()
        if not stem or stem in untimed:
            continue
        parsed = episode_ids.parse_episode_id(stem)
        if parsed and _day(parsed[0]) is not None:
            days.append(parsed[0])
    return max(days) if days else None


# Owner 2026-10-09, after the first dry run on a real bank (79% archived): one-offs archive, repeats fade. Proven
# silence alone never takes something that rests on two or more conversations below just under the decay-question
# line — `decaying`, dimmed, still on the graph; only live silence after Cicada read it carries it on to the archive
# line, at the normal pace. (A floor just above 0.2 archived a repeat after two to four days of live silence.)
PROVEN_FLOOR_MARGIN = 0.01

#: The frontmatter key (a claim's field of the same name) a page or claim gets when its own age took it below the
#: decay-question line: it then fades and archives quietly, never asked about, until it is mentioned again.
FADED_BY_AGE_KEY = "faded_by_age"


def proven_floor(nudge_threshold: float) -> float:
    """Where proven silence stops for a page or claim heard in 2+ conversations: just under the question line."""
    return float(nudge_threshold) - PROVEN_FLOOR_MARGIN


def asks(confidence_before: float, confidence_after: float, nudge_threshold: float, *, faded_by_age) -> bool:
    """Does this pass raise a decay question? Only below the line — and never for something its age took there
    (``faded_by_age``) that has not been back above the line since: a question fires when live silence carries a
    page or claim across 0.4, never as live silence continues after its age was charged."""
    if confidence_after >= nudge_threshold:
        return False
    return not (faded_by_age and confidence_before < nudge_threshold)


def conversations(episode_refs, *, untimed=frozenset()) -> int:
    """Distinct dated conversations among episode ids (``ep_<date>_<n>``). A memory export entry (``untimed``) and
    an id without a date are not one."""
    seen = set()
    for ref in _as_list(episode_refs):
        stem = str(ref or "").strip()
        if stem and stem not in untimed and episode_ids.parse_episode_id(stem) is not None:
            seen.add(stem)
    return len(seen)


def charge(confidence: float, rate: float, owed: Silence, *, conversations: int, nudge_threshold: float,
           at_least: float | None = None) -> float:
    """Confidence after one pass: proven silence first — floored at :func:`proven_floor` for something heard in 2+
    conversations, and at ``at_least`` (where a revived page stood before the mention), never raising what is
    already below them — then live silence, which may go anywhere."""
    confidence = float(confidence)
    after = confidence - rate * owed.proven_days / 7.0
    if conversations >= 2:
        after = max(after, min(confidence, proven_floor(nudge_threshold)))
    if at_least is not None:
        after = max(after, min(confidence, float(at_least)))
    return max(0.0, after - rate * owed.live_days / 7.0)


def owed(said, charged_through, learned) -> bool:
    """Is there proven silence not yet charged — a mention read after the later of when it was said and the
    watermark? A page or claim with none is settled: a further mention is a re-mention (see the writers)."""
    read_on = _day(learned)
    baseline = max([d for d in (_day(said), _day(charged_through)) if d is not None], default=None)
    return read_on is not None and baseline is not None and read_on > baseline


# --------------------------------------------------------------------------- #
# Read on time (owner ruling 2026-10-16): when a conversation is read never changes the result
# --------------------------------------------------------------------------- #

# A conversation read late — a newly connected source's history, an export imported after a page was known — counts
# as if Cicada had read it the day it was said. A mention revives a page or claim (a page to ``max(current, 0.6)``, a
# claim to ``max(current, the restatement's confidence)``) and restarts its clock the day it was said; read late, the
# revival is placed on that day and the silence since is charged, so the result is where reading it on time would have
# left it — never lower than where it stands (a mention never lowers). Only the newest such mention can matter, so the
# order the late conversations are read in, and the runs they are split across, never change the result.


#: A page's frontmatter key (a claim's field of the same name): the newest conversation said before its watermark and
#: read late, waiting for the decay pass that places it on its day (nothing is charged mid-drain, so the order and
#: the batches a drain reads in never change the result). Cleared by that pass.
READ_LATE_KEY = "read_late"


def through_day(charged_through, today: date | str, cap_days: int) -> date:
    """How far an on-time lift charges: the watermark plus at most one pass of live silence (ruling 1's cap), never
    past ``today``; ``today`` when there is no watermark."""
    end = _day(today)
    start = _day(charged_through)
    if start is None or end is None:
        return end
    return min(end, max(start, start + timedelta(days=max(0, int(cap_days)))))


def on_time(revived: float, rate: float, said, read_on, through, *, conversations: int,
            nudge_threshold: float) -> float | None:
    """Where a mention said on ``said`` leaves a page or claim had Cicada read it that day: ``revived`` on ``said``,
    less the silence from then to ``through`` (the watermark plus at most one pass of live silence,
    :func:`through_day`; a later pass charges the rest). ``read_on`` is the day Cicada read its latest mention before
    this one: silence before it is proven silence (floored for a repeat, :func:`charge`, as when that mention was
    read); silence after it, while Cicada was already watching, is live silence on time — charged in full, never
    floored. ``None`` when a date
    is missing or ``through`` is before ``said`` (nothing late to place)."""
    s, end = _day(said), _day(through)
    if s is None or end is None or end < s:
        return None
    read = _day(read_on)
    watch = min(max(s, read) if read is not None else s, end)
    owed_silence = Silence((watch - s).days, (end - watch).days, end)
    return charge(revived, rate, owed_silence, conversations=conversations, nudge_threshold=nudge_threshold)
