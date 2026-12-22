"""Stage 3 — trust-gated claim reconciliation (M5e, THE CORE).

Implements ``docs/goals/m5-prep/sleep-trust-reconciliation.md`` exactly. The
mechanical key ``K = (subject, predicate, context, observer)`` decides *which
belief slot* a claim lands in; **trust decides who may close whom**; recency only
breaks ties *within the same trust tier*; **nothing is ever deleted** (superseded
claims are stamped ``valid_to`` / ``superseded_by`` and stay in the list for the
timeline + ``git blame``).

The load-bearing protection (D2 ADDENDUM rule 3a/3b):

- **No ``agent_extracted`` / ``agent_reflected`` / ``external`` claim may close a
  human (``user_stated`` *and* origin ∈ {manual_edit, clarification}) claim.** It
  COEXISTs (recorded but flagged ``shadowed_by_human`` + a soft *divergence* nudge)
  or becomes a CONFLICT nudge.
- **Only a newer human-sourced claim supersedes a human claim** — the human edits
  their own memory via clarification/conversation, the preferred path.
- Agent-over-agent on a single-valued predicate = mechanical invalidate-and-
  supersede; multi-valued predicates coexist.

Per-epistemic × source_trust decay runs here (lowers ``confidence`` only — never
closes a claim, never touches a human claim's validity).

This module is pure trust/temporal logic. The single-vs-multi-valued cardinality
judgment is injected via ``cardinality_fn`` (default: the ``_predicates.yaml``
map). Stage 3 makes **zero LLM calls in the common mechanical path** by design —
the human-protection rule must be deterministic and auditable.
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime
from typing import Callable

from loguru import logger

from api.models.schemas import DecayClass
from api.services import decay_policy, episode_time, phone_numbers, predicates, saves_bounded
from api.services.id_utils import sanitize_id
from api.services.claims import (HAPPENED, MILESTONE, Claim, Evidence, event_cardinality, is_event, is_record,
                                 is_value_claim, same_value_attribute, stated_end)

# A cardinality oracle: predicate -> True (single-valued) | False (multi-valued).
CardinalityFn = Callable[[str], bool]

# A decay-class oracle: subject entity id -> the subject's DecayClass. Injected
# so this module stays pure trust/temporal logic with no filesystem dependency.
DecayClassFn = Callable[[str], DecayClass]

# A subject oracle (G147): the subject page's class, type, kept weeks and the
# per-type pace, read once per subject (`decay_policy.subject_lookup`).
SubjectFn = Callable[[str], "decay_policy.SubjectDecay"]

# Decay lookup (D2 table): base rate per cycle by epistemic class.
_DECAY_BASE = {"explicit": 0.02, "deductive": 0.05, "inductive": 0.10, "abductive": 0.20}
# source_trust multiplier — user_stated fades ~3x slower than routine extraction.
_DECAY_FACTOR = {
    "user_stated": 0.3,
    "agent_extracted": 1.0,
    "agent_reflected": 1.5,
    "external": 1.0,
}
# A THIRD factor (G66): the SUBJECT entity's decay class. An evergreen subject
# multiplies to 0.0 — its claims never decay — while a volatile subject's fade
# twice as fast. See ``schemas.CLAIM_DECAY_MULTIPLIERS``.

# G141 R-PJ18: `companion_app` is the app's writes (`routers/projects.py`) —
# without it an agent or Sleep claim could supersede the person's milestone or
# Log entry. Only that router (and the synthetic demo) ever sets it; no MCP tool
# accepts an `origin` (`test_human_origin_pin.py`).
_HUMAN_ORIGINS = {"manual_edit", "clarification", "companion_app"}

# G85 §2 / Wave-1 1.8: mirrors conflict_resolver.MAX_DECAY_DAYS_PER_CYCLE — a
# single decay pass never charges more than one week's worth, regardless of
# the actual elapsed gap. Independent safety rail from the one-shot
# `decayed_through` backfill migration: a future outage/paused-schedule gap
# degrades gradually over several cycles instead of one cliff.
MAX_DECAY_DAYS_PER_CYCLE = 7
#: A fact on a page that never fades is charged once this many days are owed (ROR-129, git size measured).
FACT_CHARGE_MIN_DAYS = 7


# --------------------------------------------------------------------------- #
# trust predicates (§ Definitions + §6 degenerate case)
# --------------------------------------------------------------------------- #


def is_human(c: Claim) -> bool:
    """Full human protection requires BOTH user_stated AND a human origin (§6).

    A ``user_stated`` claim whose ``origin`` is a logged harness (the agent
    extracted a first-person statement) is NOT overwrite-protected — protection
    is anchored to ``origin``, which only the manual-edit / clarification /
    companion-app (G141's Projects writes, R-PJ18) paths may set. This closes the spoofing hole where routine extraction could
    self-label its way into immunity.
    """
    return c.source_trust == "user_stated" and (c.origin or "") in _HUMAN_ORIGINS


def is_external(c: Claim) -> bool:
    return c.source_trust == "external"


def slot_observer(c: Claim) -> str:
    """The observer a claim's slot is keyed by. Cicada's own reading (``agent``) and the conversation's own assistant
    (``external:<the agent its origin names>``: ``external:claude-code`` on a ``claude-code`` claim,
    ``external:chatgpt`` on a ``chatgpt-export`` one — `entity_extractor.assistant_observer`, 2026-10-27) share one
    slot: both are read from the same conversation by the same extraction, only whose words back it differs. So a newer
    value closes an older one whichever of the two wrote it, a restatement reinforces instead of opening a second claim,
    and the bank's assistant-only claims written as ``agent`` before 2026-10-27 need no repair. The trust table and
    the owner's-words rail (`inbox_tend.may_close`) still decide: neither ever closes the person's own claim. A texted
    agent or another person (``external:<correspondent>``, G179) and every other ``external:`` keep slots of their own."""
    observer = c.observer or ""
    if observer.startswith("external:"):
        from api.services.episode_title import assistant_of
        from api.services.id_utils import sanitize_id

        # Only an assistant's origin: a harness, or a chat export. `external:linkedin` is a source's word, never the
        # conversation's assistant.
        agent = assistant_of(c.origin)
        if agent and observer == f"external:{sanitize_id(agent)}":
            return "agent"
    return observer


def K(c: Claim) -> tuple[str, str, str, str]:
    """The mechanical belief-slot key: (subject, predicate, context, observer) — the observer as
    :func:`slot_observer` reads it."""
    return (c.subject, c.predicate, c.context, slot_observer(c))


def open_(c: Claim) -> bool:
    return c.valid_to is None


def _norm_object(value: str) -> str:
    return " ".join((value or "").strip().lower().split())


def same_object(a: Claim, b: Claim) -> bool:
    return _norm_object(a.object) == _norm_object(b.object)


def _date_key(value: str | None) -> str:
    """A sortable date string; missing/blank sorts as empty (oldest)."""
    return (value or "").strip()


# --------------------------------------------------------------------------- #
# stamping helpers — _stamp_new / _close / _reinforce
# --------------------------------------------------------------------------- #


def _stamp_new(claim: Claim, settings, *, today: str, status_note: str | None = None) -> Claim:
    if not claim.recorded_at:
        claim.recorded_at = today
    if not claim.valid_from:
        claim.valid_from = today
    if not claim.authored_by:
        from api.services import engine_select

        # R-E22: on a plan cycle `litellm_model` never ran — stamp the plan's model.
        claim.authored_by = "user" if is_human(claim) else engine_select.author_model(settings)
    if status_note:
        # An out-of-band marker the renderer/app can read; carried on the dataclass
        # without breaking the claims YAML round-trip (it is not a Claim field, so
        # write_claims ignores it — it only matters within this in-memory pass + nudges).
        setattr(claim, "_status_note", status_note)
    return claim


def _close(old: Claim, *, by: Claim) -> None:
    old.valid_to = by.valid_from
    old.superseded_by = by.id
    by.supersedes = old.id


def _close_by_revision(old: Claim, *, by: Claim, episode: str, floor: bool = False) -> None:
    """:func:`_close`, made by an edited conversation's revision (G104): the same-slot rule, the removed text's, the
    pair rule. ``floor``: a day moved earlier closes the old claim on its own first day. Marks the close as this
    conversation's own (``Claim.closed_by_revision``), last, so the mark names the close as it is written; the edited-back
    rule (:func:`_edited_back`) undoes nothing else."""
    _close(old, by=by)
    if floor and old.valid_from and _date_key(old.valid_to) < _date_key(old.valid_from):
        old.valid_to = old.valid_from
    old.closed_by_revision = episode


def _merge_episodes(existing: Claim, incoming: Claim) -> None:
    for ep in incoming.source_episodes or []:
        if ep and ep not in existing.source_episodes:
            existing.source_episodes.append(ep)


def _said_refs(claim: Claim) -> list[str]:
    """A claim's conversations: its ``source_episodes`` and the ``ep_*`` documents its evidence cites."""
    refs = list(claim.source_episodes or [])
    for ev in claim.evidence or []:
        doc = str(getattr(ev, "episode", "") or "")
        if doc.startswith("ep_") and doc not in refs:
            refs.append(doc)
    return refs


def _said(claim: Claim, untimed=frozenset()) -> str | None:
    """The day a claim was last said: its latest dated conversation (:func:`_said_refs`), never a memory export
    entry (``episode_time``) or a session id. ``valid_from`` is when the fact became true in the world, not when it
    was said, so it never counts here."""
    return decay_policy.latest_said(_said_refs(claim), untimed=untimed)


def _merge_fact_class(existing: Claim, incoming: Claim) -> None:
    """Ruling 94: the fact's own class follows the newest word, except that the person's (``class_by: user``) is never
    replaced by a model's. A restatement carrying no class leaves a stored class alone, but marks a fact nobody had read
    for a class as read (``class_by: model``, no class: the default), so it fades by its page's class from now on."""
    if existing.class_by == "user" or not incoming.class_by:
        return
    if incoming.decay_class:
        existing.decay_class, existing.class_by = incoming.decay_class, incoming.class_by
    elif not existing.class_by:
        existing.class_by = incoming.class_by


def _reinforce(existing: Claim, incoming: Claim, memory_path, *, today: str | None = None, untimed=frozenset()) -> None:
    """Reaffirmation/duplicate: bump confidence + merge episodes; no new claim.

    With ``today`` (the Stage-3 pass; events pass none), age counts from when it was said, and a restatement never
    leaves a claim lower than it stood:

    * a claim not yet settled (minted or restated earlier in this run, or in one that stopped — proven silence
      still owed) keeps the higher confidence and its watermark follows the latest mention; the decay pass that
      settles it charges from there;
    * a settled claim restated in a conversation no charge has covered yet (said on or after its watermark — an
      agent's live write, with no dated conversation, is said today) is restored: the higher confidence, the
      watermark and ``recorded_at`` at today. Said before today (a capture read late), the restored confidence is
      placed on the day it was said and charged the proven silence since, never below where the claim stood — as a
      page is (``_place_on_time``, once the pass knows the subject's pace);
    * a settled claim restated in a conversation it does not already credit, said before its watermark and read
      late, counts as if read the day it was said (owner 2026-10-16): restored that day and charged the silence since
      (``_place_on_time``), never lowered — a restatement from long ago leaves it where its age puts it;
    * a memory export entry alone, or a conversation the claim already credits, gains the source only.
    """
    _merge_fact_class(existing, incoming)
    if existing.unsure:
        from api.services.inbox_tend import persons_words

        # Said again by the person since silence kept it (`silence_close`): confirmed. An agent's restatement, or an older
        # conversation read late, confirms nothing.
        # Judged in the bank: tonight's label still says words they pasted are theirs.
        if persons_words(incoming, memory_path) and str(_said(incoming, untimed) or incoming.valid_from or "")[:10] >= existing.unsure:
            existing.unsure = None
    if today is None:
        existing.confidence = max(existing.confidence, incoming.confidence)
        _merge_episodes(existing, incoming)
        if incoming.recorded_at:
            existing.recorded_at = incoming.recorded_at
        existing.decayed_through = _max_date(existing.decayed_through, incoming.decayed_through)
    else:
        said_before = _said(existing, untimed)
        unsettled = decay_policy.owed(said_before, existing.decayed_through, existing.recorded_at)
        heard = _said(incoming, untimed)
        refs = list(incoming.source_episodes or [])
        if heard is None and not (refs and all(r in untimed for r in refs)):
            heard = today   # no dated conversation and not a memory entry: an agent's live write, said now
        known = set(_said_refs(existing))
        fresh_day = decay_policy.latest_said([r for r in _said_refs(incoming) if r not in known], untimed=untimed)
        _merge_episodes(existing, incoming)
        if unsettled:
            existing.confidence = max(existing.confidence, incoming.confidence)
            existing.decayed_through = _max_date(existing.decayed_through, heard)
            if heard is not None and (said_before is None or heard > said_before):
                existing.recorded_at = today
        elif heard is not None and (not existing.decayed_through or heard >= str(existing.decayed_through)[:10]):
            if heard >= str(today)[:10]:
                existing.confidence = max(existing.confidence, incoming.confidence)
                existing.faded_by_age = None   # said again: asked like any claim
            else:
                # Said before today, read now: placed on its day by the decay pass (`_place_on_time`), which also
                # decides the faded mark, as a page's settle does.
                _defer_on_time(existing, heard, incoming.confidence)
            existing.decayed_through = _max_date(existing.decayed_through, today)
            existing.recorded_at = today
        else:
            if fresh_day is not None:
                # Said before the watermark, read late: as if read the day it was said (`_place_on_time`).
                _defer_on_time(existing, fresh_day, incoming.confidence)
            if existing.faded_by_age:
                # An older conversation that may make a one-off its age faded a repeat: the repeat floor is checked
                # once the pass knows the subject's pace (`_lift_to_repeat_floor`).
                setattr(existing, "_lift_check", True)
    # PR #20 round-2 review fix — "repeated facts lose later conversations":
    # a scalar `session_id` can only ever remember the FIRST writer, so a
    # later conversation restating the same fact would silently vanish from
    # that conversation's `GET /conversations` entity list. Merge every
    # session either claim has ever carried (first-writer scalar included)
    # into `existing.session_ids`, additive and deduped, so aggregation
    # (`session_stats._group`) credits both conversations.
    merged_sessions = existing.all_session_ids()
    for sid in incoming.all_session_ids():
        if sid not in merged_sessions:
            merged_sessions.append(sid)
    existing.session_ids = merged_sessions
    # G118 R8: a later conversation restating the fact adds its span; a
    # `reasoning` placeholder for a document the claim already cites is noise
    # (the earlier entry — span or not — already stands for that document).
    cited = {ev.episode for ev in existing.evidence}
    for ev in incoming.evidence or []:
        if ev in existing.evidence:
            continue
        if not ev.is_span() and ev.episode in cited:
            continue
        existing.evidence.append(ev)
        cited.add(ev.episode)
    # G140 Q-R6: a restatement that names an end is the newer statement of it;
    # one that names none leaves the known end alone. An agent's stated end never lands on the person's own claim
    # (``is_human``), as an agent's ending never closes it (``ending_shadowed_by_human``).
    if incoming.expected_end and not (is_human(existing) and not is_human(incoming)):
        existing.expected_end = incoming.expected_end


# --------------------------------------------------------------------------- #
# the order two values were said in on one day
# --------------------------------------------------------------------------- #

#: ``closed_why.rule`` on a value a later word of the same conversation replaced (`said_order`).
SAID_LATER = "said_later"


def _last_word(claim: Claim, episode: str, *, kind: str | None = None) -> int:
    """Where ``claim`` was last said in ``episode``: the start of its last evidence span there, ``-1`` when none.
    ``kind="user"`` counts the person's own turns only."""
    return max((ev.start for ev in claim.evidence or []
                if ev.is_span() and ev.episode == episode and (kind is None or ev.kind == kind)), default=-1)


def _span_episodes(claim: Claim) -> set[str]:
    return {ev.episode for ev in claim.evidence or [] if ev.is_span() and str(ev.episode).startswith("ep_")}


def said_order(new: Claim, existing: Claim) -> tuple[int, str]:
    """Which of two values of one day the person said last: ``(1, episode)`` when it is ``new``, ``(-1, episode)`` when
    it is ``existing``, ``(0, "")`` when the person did not say.

    Known only inside one conversation both are spans of (the latest such conversation). A value wins only when the
    person's own turn says it after everything said there for the other: a number they changed during a working session
    ("72 ... no, make it 80") is their later word. A later value in an assistant's, an agent's or another speaker's turn
    orders nothing (owner 2026-12-08: an agent's words are never the person's). Two conversations of one day are never
    ordered here (a long session can outlast one started after it), nor is a value with no span: those still ask."""
    from api.services import episode_ids

    shared = _span_episodes(new) & _span_episodes(existing)
    if not shared:
        return 0, ""
    episode = max(shared, key=lambda e: (episode_ids.parse_episode_id(e) or ("", -1), e))
    if _last_word(new, episode, kind="user") > _last_word(existing, episode):
        return 1, episode
    if _last_word(existing, episode, kind="user") > _last_word(new, episode):
        return -1, episode
    return 0, ""


def _stamp_said_later(closed: Claim, episode: str, today: str) -> None:
    """Why Sleep closed ``closed`` without asking (G118 slice 4 shape): the rule's own sentence, by Cicada."""
    from api.services import decision_why

    closed.closed_why = decision_why.make("A later word in the same conversation gave a different value",
                                          by=decision_why.RULE, at=today, rule=SAID_LATER, what="close", ref=episode)


# --------------------------------------------------------------------------- #
# the trust decision table (§3)
# --------------------------------------------------------------------------- #


def trust_decision(new: Claim, existing: Claim, *, newer: bool | None = None) -> str:
    """Return one of SUPERSEDE | COEXIST_FLAG | CONFLICT_NUDGE | REJECT | KEEP_BOTH.

    Reached only on: same key K, both open, single-valued predicate, differing
    object. Reads ``new.source_trust`` × ``existing.source_trust`` using the
    origin-gated human predicate (§6). ``newer`` overrides the day comparison: a value said later the same day
    (:func:`said_order`) is newer.
    """
    new_human = is_human(new)
    old_human = is_human(existing)

    # Treat a user_stated-but-agent-origin claim as agent_extracted for the table
    # (it keeps user_stated source_trust for retrieval weight, but is not
    # overwrite-protected and cannot supersede a real human, either).
    def tier(c: Claim, human: bool) -> str:
        if human:
            return "user_stated"
        if c.source_trust == "external":
            return "external"
        if c.source_trust == "agent_reflected":
            return "agent_reflected"
        # agent_extracted OR user_stated-but-not-human
        return "agent_extracted"

    new_t = tier(new, new_human)
    old_t = tier(existing, old_human)
    if newer is None:
        newer = _date_key(new.valid_from) > _date_key(existing.valid_from)

    # ----- existing is a protected human claim -----
    if old_t == "user_stated":
        if new_t == "user_stated":
            # human over human: newer supersedes; equal/ambiguous date => ask.
            return "SUPERSEDE" if newer else "CONFLICT_NUDGE"
        # agent / external can NEVER close a human => coexist + soft divergence.
        return "COEXIST_FLAG"

    # ----- new is a (real) human claim correcting a machine claim -----
    if new_t == "user_stated":
        return "SUPERSEDE"  # human corrects agent/external

    # ----- agent_extracted (new) -----
    if new_t == "agent_extracted":
        if old_t == "agent_extracted":
            return "SUPERSEDE" if newer else "CONFLICT_NUDGE"
        if old_t == "agent_reflected":
            return "SUPERSEDE"  # extraction > reflection
        if old_t == "external":
            return "SUPERSEDE" if newer else "CONFLICT_NUDGE"

    # ----- agent_reflected (new) -----
    if new_t == "agent_reflected":
        if old_t == "agent_extracted":
            return "REJECT"  # a guess must not close an observation
        if old_t == "agent_reflected":
            return "SUPERSEDE" if newer else "KEEP_BOTH"
        if old_t == "external":
            return "COEXIST_FLAG"

    # ----- external (new) -----
    if new_t == "external":
        if old_t == "agent_extracted":
            return "CONFLICT_NUDGE"
        if old_t == "agent_reflected":
            return "SUPERSEDE"
        if old_t == "external":
            return "SUPERSEDE" if newer else "KEEP_BOTH"

    return "KEEP_BOTH"


# --------------------------------------------------------------------------- #
# nudge / audit records
# --------------------------------------------------------------------------- #


def _entity_name(claim: Claim) -> str:
    return claim.subject.replace("-", " ").title()


def _claim_option(key: str, claim: Claim, today: str) -> dict:
    """One question option backed by a claim, described by the day it was last said.

    The description is the one clause ``Last mentioned <day>``: no age (it would freeze, ``inbox_wording`` words the
    age at read) and no conversation id (the person never needs one). The conversation it came from rides beside it
    as ``source_episode``, which the reader uses to date and compare the two sides. ``observed_at`` and
    ``last_referenced`` keep their stored meaning."""
    observed = claim.valid_from or claim.recorded_at
    said = _said(claim) or str(observed or "")[:10]
    option = {
        "key": key,
        "label": claim.object,
        "description": f"Last mentioned {said or 'unknown'}",
        "claim_id": claim.id,
        "observed_at": observed,
        "last_referenced": observed,
    }
    episode = (claim.source_episodes or [""])[0]
    if episode:
        option["source_episode"] = episode
    return option


def _conflict_nudge(existing: Claim, new: Claim, today: str) -> dict:
    """A conflict nudge carrying the G60 question object.

    ``today`` is the reconciliation reference date, so the age phrases in each
    option's description are computed once at generation time (``age_days`` is
    re-derived at read time by ``inbox_service``).
    """
    name = _entity_name(new)
    return {
        "id": new.subject,
        "action": "conflict_nudge",
        "entity": {"name": name},
        "predicate": new.predicate,
        # G97/G115: the conversation that raised the question. The freshest
        # (new) claim's last episode — what `inbox_context` would pick anyway,
        # persisted so the item stays answerable if the claim is later closed.
        # G61 phase 2 S0: this is the only source_episode key — a second,
        # older literal ([0]) used to override it.
        "source_episode": (new.source_episodes or [None])[-1],
        "question": predicates.predicate_question(new.predicate, name),
        "allow_other": True,
        "allow_defer": True,
        "conflict_context": (
            f"Conflicting beliefs about {name} "
            f"({new.predicate}): '{existing.object}' vs '{new.object}'."
        ),
        "options": [
            _claim_option("a", existing, today),
            _claim_option("b", new, today),
            {
                "key": "both",
                "label": "Both are true (different contexts)",
                "description": "Keep both claims, each tagged with its context",
                "claim_id": None,
            },
        ],
        "trigger": "sleep/conflict_resolution",
        "claim_id": new.id,
        "existing_claim_id": existing.id,
    }


def _divergence_nudge(existing: Claim, new: Claim) -> dict:
    return {
        "id": new.subject,
        "action": "divergence_nudge",
        "entity": {"name": _entity_name(new)},
        "conflict_context": (
            f"You said {_entity_name(new)} {new.predicate} '{existing.object}'; "
            f"I'm now reading '{new.object}'. Keep your statement?"
        ),
        "options": [
            f"Keep my statement ({existing.object})",
            f"Update to {new.object}",
            "Both true: different context",
        ],
        "source_episode": (new.source_episodes or [""])[0],
        "trigger": "sleep/conflict_resolution",
        "claim_id": new.id,
        "existing_claim_id": existing.id,
    }


def _normalization_audit_nudge(raw_label: str, canonical: str, claim: Claim,
                               covered: list[Claim] | None = None) -> dict:
    """One fold question for a pair: ``claim`` opens it, ``covered`` are the
    other claims the pass kept under the same fold (``covered_claims``, the
    refs a "wrong fold" answer repoints)."""
    return {
        "id": claim.subject,
        "action": "normalization_audit",
        "entity": {"name": _entity_name(claim)},
        "conflict_context": (
            f"Predicate '{raw_label}' was auto-folded to canonical '{canonical}'. "
            f"Confirm this fold is correct."
        ),
        "options": ["Correct fold", "Wrong fold: keep separate"],
        "source_episode": (claim.source_episodes or [""])[0],
        "trigger": "sleep/conflict_resolution",
        "claim_id": claim.id,
        # G113 slice 3: persisted so `_resolve_normalization` can un-merge the
        # raw label from `_predicates.yaml` on a "wrong fold" answer without
        # re-deriving it from the (already-folded) claim on disk.
        "raw_predicate": raw_label,
        "canonical_predicate": canonical,
        "covered_claims": [{"entity_id": c.subject, "claim_id": c.id} for c in covered or []
                           if (c.subject, c.id) != (claim.subject, claim.id)],
    }


# --------------------------------------------------------------------------- #
# events (G141 §5.1) — happenings and milestones never reach the K table
# --------------------------------------------------------------------------- #

# R-PJ4 §5.1 rule 3: an equal-date tie in a milestone slot is broken by
# lifecycle rank, never by `trust_decision`'s date test (which would turn a
# same-day "create, then mark done" into a conflict).
_LIFECYCLE_RANK = {"planned": 0, "ongoing": 0, "done": 1, "missed": 1, "dropped": 1}


def _stamp_event(claim: Claim, settings, *, today: str) -> Claim:
    """`_stamp_new`, then R-PJ3: a done or dropped happening is born closed."""
    _stamp_new(claim, settings, today=today)
    if claim.predicate == HAPPENED and claim.status in ("done", "dropped"):
        claim.valid_to = claim.valid_from
    return claim


def _close_event(old: Claim, *, by: Claim) -> None:
    """`_close`, never earlier than `old` opened (R-PJB27): a backdated `on`
    must not write a window that closes before it opens — the
    `claim_expiry.closing_date` rule."""
    _close(old, by=by)
    if old.valid_from and _date_key(old.valid_to) < _date_key(old.valid_from):
        old.valid_to = old.valid_from


def _span_list(c: Claim) -> list[Evidence]:
    return [e for e in c.evidence if e.is_span()]


def _overlap(a: Evidence, b: Evidence) -> int:
    if a.episode != b.episode:
        return 0
    return max(0, min(a.end, b.end) - max(a.start, b.start))


def _withdrawn(c: Claim, slot: list[Claim]) -> bool:
    return bool(c.superseded_by) and any(r.id == c.superseded_by and is_record(r) for r in slot)


def _reread_twin(new: Claim, slot: list[Claim], *, ending: bool = False) -> Claim | None:
    """The closed claim ``new`` is a re-read of (G104): a closed, non-withdrawn claim every conversation ``new`` was
    heard in already cites, with ``new``'s id — or, failing that, the same slot (``K``) and object.

    Why the content match and not only the id: a claim id hashes its ``valid_from``, and ruling 34 (2026-10-22) moved a
    conversation's day from its UTC stamp to the person's local day, so re-reading a conversation said between local and
    UTC midnight (a resumed session, a Messages or folder edit, an export upgrading a relay) mints a different id for
    the same belief. Matching on what the claim says, gated on its own conversations, holds for any future change to
    how a day is read too; an alias for the old UTC-day id would need the episode's stamp here and the old rule kept
    alive. ``ending`` (an ending record, born closed on its own day) prefers a record whose ``valid_to`` is its
    ``valid_from`` over a claim the ending closed."""
    heard = set(new.source_episodes or [])
    if not heard:
        return None

    def reread(c: Claim) -> bool:
        return not open_(c) and not _withdrawn(c, slot) and heard <= set(_said_refs(c))

    by_id = next((c for c in slot if c.id == new.id and reread(c)), None)
    if by_id is not None:
        return by_id
    same = [c for c in slot if K(c) == K(new) and same_object(c, new) and reread(c)]
    if ending:
        same.sort(key=lambda c: (str(c.valid_to or "")[:10] != str(c.valid_from or "")[:10], not c.supersedes))
    return same[0] if same else None


#: The reason recorded when an edited conversation, edited back, takes the place of its own correction (G104).
EDITED_BACK = "edited_back"
#: Why a revision rule left a claim as it was: the person picked it in the inbox (`Claim.picked`, G104 shape 3).
PICKED = "picked"
#: How far a chain of one conversation's own corrections is walked (each edit adds one link).
_CHAIN_MAX = 64


def _only_this_conversation(c: Claim, ep: str) -> bool:
    """``c`` rests on ``ep`` alone and nobody else's word: not the person's own, an agent's write, an event, a record (a
    withdrawal, an ending's), a book's mark, or history ``claim_recovery`` put back."""
    from api.services.claims import is_mark, is_recovered_history

    support = {e.episode for e in c.evidence or []} | set(c.source_episodes or [])
    return (support == {ep} and not is_human(c) and not c.recorded_ts and not is_event(c)
            and not is_record(c) and not is_mark(c) and not is_recovered_history(c))


def _corrected_by(c: Claim, ep: str) -> bool:
    """``c`` is closed by ``ep``'s own revision (the mark :func:`_close_by_revision` writes, and nothing else) and rests on
    ``ep`` alone. A close with no mark — the person's pick, Sleep's inbox settle, an agent's, an ordinary update, any
    close written before the mark existed — is never this conversation's correction (review 4 F3, 2026-11-26)."""
    return c.closed_by_revision == ep and _only_this_conversation(c, ep)


def _edited_back(new: Claim, twin: Claim, slot: list[Claim], revising: dict, revised: dict[str, str] | None,
                 redated: dict[str, str] | None,
                 said_now: frozenset[str] = frozenset()) -> tuple[Claim, frozenset[str]] | None:
    """The open claim ``new`` may take the place of, and the closed claims of the chain before it, when ``twin`` (the closed claim ``new`` re-reads) was closed only
    because this same conversation corrected itself and the conversation now says it again (G104, 2026-11-25), else
    ``None`` — and then "a re-read never undoes a close" holds as before. All of:

    1. ``new`` is heard in one conversation only, and that conversation is a revision read in this run that may close
       (``revising``: never a transcript's cap, a book, a re-read that is not a revision).
    2. ``twin`` and every claim after it in its ``superseded_by`` chain rest on that conversation alone
       (:func:`_only_this_conversation`); the chain ends in an OPEN claim (the one that took its place); and every
       closed link of it carries the mark of a close this conversation's revision made (``closed_by_revision`` naming
       it, :func:`_corrected_by`). A close by another conversation's claim, the person (a pick in the inbox), Sleep's
       inbox settle, an agent, a withdrawal or ending record, decay (closed with no successor), an ordinary update, or
       any close written before the mark existed breaks the chain: nothing is undone. So does such a close before
       ``twin`` (a claim ``twin`` superseded, whose ``superseded_by`` names it back): every closed link, both ways.
    3. The text says so, tested by what a refusal costs (reviews 4 to 6, 2026-11-26). **In the open claim's own slot**
       it gives way at once with no reading (``redated``, ``revised``), and a refusal leaves what happened before this
       rule, so the test is strict: ``new`` is not a restatement of that open claim (the same object, start and end: a
       claim never takes its own place), and where the two carry other days the day moved back
       (`revision_pairs.moved`): ``new``'s is said by the changed lines and none of the open claim's is still said by
       any line of the conversation; where the days are the same (a value), the open claim's own words are gone
       (``revised``). An open claim that has since won against another (`revision_pairs.won_elsewhere`: the person's
       pick) is not replaced. **Under another wording** nothing here closes the open claim: ``new`` is born beside it
       and only the pair rule may close it, on its own test and two readings after Stage 3. Where the pair rule itself
       closed ``twin`` (its successor is worded otherwise), ``new`` is born whenever the changed lines say its day
       and this same re-read does not state the open claim too (``said_now``: then the conversation says both days
       and nothing was undone): before the pair rule ``twin`` was open and this was the same claim said again, so
       both open is what there was, and refusing would leave the edited day current alone. Otherwise (a same-slot
       close, then a reworded claim) the strict test above.
    """
    eps = set(new.source_episodes or [])
    if len(eps) != 1 or not revising:
        return None
    (ep,) = eps
    rev = revising.get(ep)
    if rev is None or not _corrected_by(twin, ep):
        return None
    seen = {twin.id}
    by_id = {c.id: c for c in slot}
    link = twin
    for _ in range(_CHAIN_MAX):
        nxt = by_id.get(link.superseded_by or "")
        if nxt is None or nxt.id in seen or not _only_this_conversation(nxt, ep):
            return None
        if open_(nxt):
            break
        if not _corrected_by(nxt, ep):
            return None
        seen.add(nxt.id)
        link = nxt
    else:
        return None
    tail = nxt
    # The corrections before ``twin`` (an edit back and forth: A, B, A, B) are this conversation's own history too; a
    # close before it that is not (the person's pick of ``twin``, an agent's) leaves the chain as it is (review 4 F3).
    link = twin
    for _ in range(_CHAIN_MAX):
        prev = by_id.get(link.supersedes or "")
        if prev is None or prev.id in seen or prev.superseded_by != link.id:
            break
        if not _corrected_by(prev, ep):
            return None
        seen.add(prev.id)
        link = prev
    chain = frozenset(seen)
    from api.services import revision_pairs

    said = revision_pairs.Said(rev)
    days_new = (str(new.valid_from or "")[:10], str(new.expected_end or "")[:10])
    days_tail = (str(tail.valid_from or "")[:10], str(tail.expected_end or "")[:10])
    if K(tail) != K(new):
        # Under another wording nothing here closes the open claim: only the pair rule may, on its own test of the
        # whole conversation and two readings, after Stage 3 (`revision_pairs.candidates`, `apply`).
        if not revision_pairs.reworded(tail, new, ep):
            return None
        after = by_id.get(twin.superseded_by or "")
        if after is not None and K(after) != K(twin):
            # The pair rule closed ``twin``; before that rule it stayed open and this restatement was simply the same
            # claim again. So it is born whenever the changed lines say its day, and both are open until two readings
            # say otherwise: what happened before the rule, never the edited day alone (reviews 5 and 6: every
            # narrower test of the text refused a true undo, or let a mention through, on some wording of the edit).
            # Unless this same re-read states the open claim too (``said_now``: its id among the claims the
            # revisions read now): then the conversation still says both, and nothing was undone.
            return (tail, chain) if tail.id not in said_now and revision_pairs.restates(tail, new, said) else None
        return (tail, chain) if revision_pairs.moved(tail, new, said) else None
    # The same slot: the open claim gives way at once, with no reading (`redated`, `revised`), and refusing leaves
    # what happened before this rule (the restatement folds into its closed twin). So the strict test.
    if days_new == days_tail:
        if same_object(tail, new):
            return None   # a restatement of the claim that is current never takes its place (review 4, F2a)
    elif not revision_pairs.moved(tail, new, said):
        return None       # the day did not move back: the tail's is still said somewhere, or the restored one is not
    # Review 5: the open claim may since have won against another claim (the person's pick in the inbox, an ordinary
    # update). Then it is not this conversation's to replace: the restatement folds as before this rule. (Under
    # another wording, above, it is born beside it and `revision_pairs.apply` refuses the close.)
    if revision_pairs.won_elsewhere(tail, ep, slot):
        return None
    if (redated or {}).get(tail.id) == ep and same_object(tail, new):
        return tail, chain
    if (revised or {}).get(tail.id) == ep:
        return tail, chain
    return None


def _revised_entry(old: Claim, new: Claim) -> dict:
    """The audit of a revision's replacement; one made by a conversation edited back says so (an enum)."""
    entry = {"action": "revised", "closed": old.id, "by": new.id}
    if getattr(new, "_edited_back", None):
        entry["why"] = EDITED_BACK
    return entry


def _fresh_id(new: Claim, tail: Claim, slot: list[Claim]) -> str:
    """An id for ``new`` no claim on the page holds, the same on every run over the same state: a claim id carries its
    day (`entity_extractor._emit_claim_id`), so a restatement minted the closed claim's own id again."""
    import hashlib

    taken = {c.id for c in slot}
    if new.id not in taken:
        return new.id
    day = str(new.valid_from or "")[:10] or "undated"
    for n in range(_CHAIN_MAX):
        digest = hashlib.sha1(f"{new.id}\x00{tail.id}\x00{n}".encode("utf-8")).hexdigest()[:8]
        cid = f"clm_{day}_{digest}"
        if cid not in taken:
            return cid
    raise ValueError("no fresh claim id")


def _auto_settle_target(new: Claim, slot: list[Claim]) -> str | None:
    """R-PJ19 (R-PJB25): Sleep may settle only conservatively — a done happening
    closes an OLDER open ongoing one on the same subject when they share at
    least two linked non-owner participants. No production caller until PJ-7."""
    mine = {p.get("entity") for p in new.participants if p.get("entity") and p.get("role") != "owner"}
    hits = [c.id for c in slot
            if c.predicate == HAPPENED and c.status == "ongoing" and open_(c)
            and _date_key(c.valid_from) < _date_key(new.valid_from)
            and len(mine & {p.get("entity") for p in c.participants if p.get("entity") and p.get("role") != "owner"}) >= 2]
    return hits[0] if len(hits) == 1 else None


def reconcile_events(new: Claim, slot: list[Claim], settings, *, today: str, nudges: list[dict],
                     audit: list[dict], absorbed: set[str]) -> None:
    """The event branch of `reconcile_stage3` (G141 §5.1). The general `K`
    table is never reached for an event: two milestones of one project share `K`
    and would read as a conflict. Mutates `slot`; nothing is deleted."""
    if new.predicate == HAPPENED:
        _reconcile_happening(new, slot, settings, today=today, audit=audit, absorbed=absorbed)
    else:
        _reconcile_milestone(new, slot, settings, today=today, nudges=nudges, audit=audit)


def _reconcile_happening(new, slot, settings, *, today, audit, absorbed) -> None:
    # A reinforce moves `recorded_at` only when the incoming claim carries one
    # (`_reinforce`); Sleep-shaped claims arrive without it, and rule 2's
    # "the quiet clock resets" must hold for them too.
    new.recorded_at = new.recorded_at or today
    winner = None
    # 1. Span identity, same status: a G104 re-read that rewords the same
    #    happening, or an agent's live write and that night's Sleep, fold into one.
    best, best_ov = None, 0
    for c in slot:
        if c.predicate != HAPPENED or c.status != new.status or c.id in absorbed or _withdrawn(c, slot):
            continue
        ov = max((_overlap(a, b) for a in _span_list(c) for b in _span_list(new)), default=0)
        if ov > best_ov:
            best, best_ov = c, ov
    if best is not None:
        _reinforce(best, new, getattr(settings, "memory_path", None))
        absorbed.add(best.id)
        winner = best
    else:
        # 2. Same day and words; an ongoing restatement whatever its day.
        for c in slot:
            if c.predicate == HAPPENED and c.status == new.status and same_object(c, new) \
                    and not _withdrawn(c, slot) \
                    and (c.valid_from == new.valid_from or (new.status == "ongoing" and open_(c))):
                _reinforce(c, new, getattr(settings, "memory_path", None))
                winner = c
                break
    if winner is not None:
        setattr(new, "_folded_into", winner.id)
    else:
        winner = _stamp_event(new, settings, today=today)
        slot.append(winner)
    # 4. Settles — also when `new` folded into an existing done/dropped claim
    #    (R-PJB29): that claim is then the closer.
    target = getattr(new, "_settles", None)
    if not target and winner is new and getattr(settings, "auto_settle", False):
        target = _auto_settle_target(new, slot)
    if not target or winner.status not in ("done", "dropped"):
        return
    thread = next((c for c in slot if c.id == target and c.predicate == HAPPENED and c.status == "ongoing"
                   and open_(c)), None)
    if thread is None:
        setattr(new, "_settle_result", "missing")
    elif is_human(thread) and not is_human(new):
        setattr(new, "_settle_result", "refused")          # R-PJB14
    else:
        _close_event(thread, by=winner)
        setattr(new, "_settle_result", "closed")
        audit.append({"action": "supersede", "closed": thread.id, "by": winner.id})


def _reconcile_milestone(new, slot, settings, *, today, nudges, audit) -> None:
    new.recorded_at = new.recorded_at or today
    # 3. One slot per (subject, milestone, slug) ACROSS observers (R-PJ4).
    head = next((c for c in slot if c.predicate == MILESTONE and open_(c) and same_object(c, new)), None)
    if head is None:
        slot.append(_stamp_event(new, settings, today=today))
        return
    if head.status == new.status and (head.target or None) == (new.target or None) \
            and (head.text or "").strip() == (new.text or "").strip():
        _reinforce(head, new, getattr(settings, "memory_path", None))
        setattr(new, "_folded_into", head.id)
        return
    if is_human(head) and not is_human(new):
        # An agent never closes the person's milestone: coexist + a divergence
        # item — a G113 verdict for free (§5.1 rule 3).
        slot.append(_stamp_event(new, settings, today=today))
        setattr(new, "_status_note", "shadowed_by_human")
        nudges.append({**_divergence_nudge(head, new),
                       "conflict_context": (f"You set {head.text} as {head.status}"
                                            + (f" for {head.target}" if head.target else "")
                                            + f"; I'm now reading {new.status}"
                                            + (f" for {new.target}" if new.target else "") + ". Keep your statement?"),
                       "options": [f"Keep my statement ({head.status})", f"Update to {new.status}",
                                   "Both true: different context"]})
        return
    newer = _date_key(new.valid_from) > _date_key(head.valid_from)
    same_day = _date_key(new.valid_from) == _date_key(head.valid_from)
    # R-PJB27: the person's own edit always stands — over an agent head (as
    # `trust_decision`'s "human corrects agent") and over their own earlier
    # head, whatever `on` says; agent-over-agent is ordered by date, then rank.
    if is_human(new) or newer or (same_day and _LIFECYCLE_RANK.get(new.status, 0)
                                  >= _LIFECYCLE_RANK.get(head.status, 0)):
        _close_event(head, by=_stamp_event(new, settings, today=today))
        slot.append(new)
        audit.append({"action": "supersede", "closed": head.id, "by": new.id})
        return
    audit.append({"action": "rejected", "kept": head.id, "dropped": new.id})


# --------------------------------------------------------------------------- #
# the algorithm (§2)
# --------------------------------------------------------------------------- #


def _departed_on(new: Claim, slot: list[Claim], over: set[str], untimed=frozenset(),
                 canonical: str | None = None, mine: frozenset[str] = frozenset()) -> str | None:
    """The latest day a departure from ``new``'s place was said on this page, or ``None`` (2026-10-14 review).

    A departure is a claim on the same subject and object whose predicate is an ``over`` label ("left", kept under
    its own label when nothing was open) or whose own words are one ("Bob previously worked at Acme", an ending
    record) — so the order claims are read in never decides the belief: a re-read of the older conversation, an
    older mention read after the departure, or "left" listed before "works at" in one extraction. ``mine``: the claims
    of a conversation edited back that its own corrections closed (:func:`_edited_back`) — a correction, not a
    departure."""
    days = []
    target = _norm_object(new.object)
    for c in slot:
        # Cheapest tests first: on the owner's page this runs over thousands of claims per placement.
        if c is new or (not over and c.valid_to is None) or c.subject != new.subject \
                or _norm_object(c.object) != target or is_event(c) or is_record(c) or c.id in mine:
            continue
        said_label = bool(over) and (predicates._slugify_predicate(c.predicate) in over or (
            c.predicate in (new.predicate, canonical) and c.valid_to is not None and _says_any(c.text, over)))
        if said_label:
            days.append(_said(c, untimed) or c.valid_from)
        elif _ended_span(c, new, canonical, slot):
            # 2026-10-29 (the vetted past-roles re-run): a belief on this page that HELD and then ENDED — closed by
            # an expiry, the person's edit, a newer value or an ending read earlier — is a departure on the day it
            # ended, whatever words closed it. Without this only an ending's own words counted, so an older mention
            # read after the close ("enrolled at <school>", read after "graduated") reopened what had finished.
            days.append(c.valid_to)
    days = [str(d)[:10] for d in days if d]
    return max(days) if days else None


def _ended_span(c: Claim, new: Claim, canonical: str | None, slot: list[Claim]) -> bool:
    """``c`` is the same belief as ``new`` (its predicate, or the canonical a start or ending folds into) and it held
    for a while and then ended: closed with ``valid_to`` after ``valid_from``, and not withdrawn (a retraction says it
    was never true, which ends nothing). A born-closed record (``valid_to == valid_from``: "worked at", an ending's own
    record) is left to the label rule above."""
    if c.predicate not in (new.predicate, canonical) or c.valid_to is None or _withdrawn(c, slot):
        return False
    return _date_key(c.valid_to) > _date_key(c.valid_from)


def ended_since(c: Claim, page_claims: list[Claim], predicate: str, said: str | None) -> bool:
    """Has the belief ``c`` would state (``predicate`` about ``c``'s object) held and ended on this page on or after
    ``said``? The live reconciler's departure rule (:func:`_ended_span`), for a reader that is not placing a claim
    (`past_roles_repair`): a start said before the end it would reopen is history."""
    probe = dataclasses.replace(c, predicate=predicate)
    day = str(said or c.valid_from or "")[:10]
    return any(o is not c and o.subject == c.subject and same_object(o, c) and not is_event(o) and not is_record(o)
               and _ended_span(o, probe, predicate, page_claims) and day <= str(o.valid_to)[:10]
               for o in page_claims)


def _says_any(text: str, labels: set[str]) -> bool:
    words = "-" + predicates._slugify_predicate(text or "") + "-"
    return any(f"-{label}-" in words for label in labels)


def _place_claim(new: Claim, slot: list[Claim], settings, today: str, cardinality_fn: CardinalityFn,
                 nudges: list[dict], audit: list[dict], untimed=frozenset(), over: set[str] = frozenset(),
                 canonical: str | None = None, revised: dict[str, str] | None = None,
                 redated: dict[str, str] | None = None, revising: dict | None = None,
                 said_now: frozenset[str] = frozenset()) -> Claim | None:
    """One non-event incoming claim against its subject's slot (the K table).
    Returns the claim the page keeps for it — ``new``, or the existing claim a
    restatement reinforced — or ``None`` when it is not stored (a conflict to
    ask about, or rejected).

    ``over`` — the labels that end ``new``'s predicate: a mention said on or before a departure already on the page
    is kept as closed history, never reopened (2026-10-14 review) — and so is one said on or before the end of the same
    belief the page holds as having held and ended, however it was closed (:func:`_ended_span`, 2026-10-29). A claim whose id the page already holds closed, read
    again from a conversation that claim already cites (G104), stays closed: a re-read never undoes a close, and never
    doubles an id — except a claim closed only because this same conversation corrected itself, which a revision of it
    read now states again (``revising``, :func:`_edited_back`, 2026-11-25): the restatement is born under an id of its
    own and takes the correction's place by the rule that already exists for it; the closed claims stay as they are.
    A withdrawn claim restated is a fresh assertion (``cicada_retract_claim``'s rule), as before.

    ``revised`` (G104, owner 2026-11-03): open claims only the removed text of an edited conversation said, by id, with
    that conversation (`episode_revision`). A new value read from that same conversation's revision closes one cleanly
    — the source corrected itself, so there is nothing to ask. A value from any other conversation meets the table as
    before: a later conversation saying something different is an update or a conflict.

    ``redated`` (G104 slice 3, review): open claims whose only conversation was edited so that the SAME relationship now
    carries another start or end (`episode_revision.redated`). The date was said on another line than the claim's span,
    so the claim is not "removed text" and ``revised`` cannot name it; the revision's own dated claim replaces it the way
    a same-revision new value does — closed, ``superseded_by`` the new one, no question."""
    mine: frozenset[str] = frozenset()
    twin = _reread_twin(new, slot)
    if twin is not None:
        back = _edited_back(new, twin, slot, revising or {}, revised, redated, said_now)
        if back is None:
            _merge_episodes(twin, new)
            return twin
        tail, mine = back
        # G104 (2026-11-25): the conversation was edited back. ``new`` is born under an id of its own (the closed claim
        # and the chain after it stay as they are: history reads A, then B, then A again) and meets ``tail`` below.
        new.id = _fresh_id(new, tail, slot)
        setattr(new, "_edited_back", twin.id)
        audit.append({"action": "revision_edited_back", "restates": twin.id, "as": new.id, "kept": tail.id})
    if not is_human(new):
        departed = _departed_on(new, slot, over, untimed, canonical, mine)
        said = str(_said(new, untimed) or new.valid_from or today)[:10]
        if departed is not None and said <= departed:
            _stamp_new(new, settings, today=today)
            new.valid_to = max(departed, str(new.valid_from or departed)[:10])
            slot.append(new)
            audit.append({"action": "after_departure", "kept_closed": new.id})
            return new
    value = is_value_claim(new)
    if value:
        _adopt_value_attribute(new, slot)
    same_key_open = [c for c in slot if open_(c) and K(c) == K(new)]

    if not same_key_open:
        slot.append(_stamp_new(new, settings, today=today))
        return new

    if redated and not value:
        old = next((c for c in same_key_open if redated.get(c.id) in (new.source_episodes or [])
                    and same_object(c, new)), None)
        if old is not None and old.picked:
            # G104 shape 3 (2026-12-06): the person picked this claim in the inbox; an edit of its conversation never
            # replaces it. The re-read's day meets it as a restatement below (what happened before this rule).
            audit.append({"action": "revision_kept", "kept": old.id, "why": PICKED})
            old = None
        if old is not None and old.id == new.id:
            # Only the stated end moved (a claim's id hashes its start): the claim says it now.
            old.expected_end = new.expected_end
            _reinforce(old, new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
            audit.append({"action": "revision_redated", "kept": old.id})
            return old
        if old is not None:
            # A date moved earlier closes the old claim on its own first day.
            _close_by_revision(old, by=_stamp_new(new, settings, today=today), episode=redated[old.id], floor=True)
            slot.append(new)
            audit.append(_revised_entry(old, new))
            return new

    single = value or cardinality_fn(new.predicate)

    if not single:
        # Multi-valued: coexist unless an exact-object duplicate exists.
        dup = next((c for c in same_key_open if same_object(c, new)), None)
        if dup is None:
            slot.append(_stamp_new(new, settings, today=today))
            return new
        _reinforce(dup, new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
        return dup

    # Single-valued: ≤1 open per slot.
    existing = same_key_open[0]
    if same_object(existing, new):
        _reinforce(existing, new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
        return existing

    if revised and existing.id in revised and set(new.source_episodes or []) == {revised[existing.id]}:
        from api.services.inbox_tend import may_close

        if existing.picked:
            # G104 shape 3 (2026-12-06): the person picked the claim the edit took out; the conversation's new word
            # never replaces their answer, nor does the table close it as an update. Ask.
            nudges.append(_conflict_nudge(existing, new, today))
            audit.append({"action": "revision_kept", "kept": existing.id, "why": PICKED, "asked": new.id})
            return None
        if not value or may_close(new, [existing], getattr(settings, "memory_path", None)):
            _close_by_revision(existing, by=_stamp_new(new, settings, today=today), episode=revised[existing.id])
            slot.append(new)
            audit.append(_revised_entry(existing, new))
            return new
    action = trust_decision(new, existing)
    # One day, one conversation (2026-12-07): the value the person said last in it is the newer one, so the table runs
    # as for a newer day (`said_order`). Unordered, the pair asks as before; a value the person picked is never ordered away.
    order, said_in = 0, ""
    if (value and action == "CONFLICT_NUDGE" and _date_key(new.valid_from) == _date_key(existing.valid_from)
            and not existing.picked and not new.picked):
        order, said_in = said_order(new, existing)
        if order > 0 and trust_decision(new, existing, newer=True) != "SUPERSEDE":
            order = 0
        if order < 0 and trust_decision(existing, new, newer=True) != "SUPERSEDE":
            order = 0
    if value and action in ("SUPERSEDE", "CONFLICT_NUDGE"):
        # The owner's-words rail (`inbox_tend.may_close`, review 2026-10-17): a value resting only on the assistant's or
        # another speaker's words never closes one resting on the person's own — in either order. Ask instead.
        from api.services.inbox_tend import may_close

        older = _date_key(new.valid_from) < _date_key(existing.valid_from) or order < 0
        winner, loser = (existing, new) if older else (new, existing)
        if not may_close(winner, [loser], getattr(settings, "memory_path", None)):
            nudges.append(_conflict_nudge(existing, new, today))
            audit.append({"action": "value_kept_for_persons_words", "kept": existing.id, "asked": new.id})
            return None
    if order > 0:
        _close(existing, by=_stamp_new(new, settings, today=today))
        _stamp_said_later(existing, said_in, today)
        slot.append(new)
        audit.append({"action": "supersede_said_later", "closed": existing.id, "by": new.id, "episode": said_in})
        return new
    if order < 0:
        # Said earlier in the conversation than the value the page holds: history, closed by it, never a question.
        _stamp_new(new, settings, today=today)
        new.valid_to, new.superseded_by = existing.valid_from, existing.id
        _stamp_said_later(new, said_in, today)
        slot.append(new)
        audit.append({"action": "superseded_said_earlier", "kept": existing.id, "closed": new.id, "episode": said_in})
        return new
    if value and action == "CONFLICT_NUDGE" and _date_key(new.valid_from) < _date_key(existing.valid_from):
        # A value said BEFORE the one the page holds (a drain reads conversations in any order): it is history,
        # closed by the first value said after it — never a question, never lost, and never overlapping another
        # closed value of the same attribute.
        _stamp_new(new, settings, today=today)
        after = min((c for c in slot if K(c) == K(new) and is_value_claim(c)
                     and _date_key(c.valid_from) > _date_key(new.valid_from)),
                    key=lambda c: _date_key(c.valid_from), default=existing)
        new.valid_to = after.valid_from
        new.superseded_by = after.id
        slot.append(new)
        audit.append({"action": "superseded_on_arrival", "kept": existing.id, "closed": new.id})
        return new
    if action == "SUPERSEDE":
        _close(existing, by=_stamp_new(new, settings, today=today))
        slot.append(new)
        audit.append({"action": "supersede", "closed": existing.id, "by": new.id})
        return new
    if action == "COEXIST_FLAG":
        slot.append(_stamp_new(new, settings, today=today, status_note="shadowed_by_human"))
        nudges.append(_divergence_nudge(existing, new))
        return new
    if action == "CONFLICT_NUDGE":
        nudges.append(_conflict_nudge(existing, new, today))
    elif action == "REJECT":
        audit.append({"action": "rejected", "kept": existing.id, "dropped": new.id})
    elif action == "KEEP_BOTH":
        slot.append(_stamp_new(new, settings, today=today))
        return new
    return None


def _number_question(new: Claim, existing: Claim | None, reason: str) -> dict:
    """One question about a number, through the two-claim answer path (``kind: divergence``, `inbox_service`), in words
    with no digit and no token. The digits are for the app to show (`/people/numbers/reveal`), and only there."""
    name = _entity_name(new)
    if existing is not None:
        question = f"Did {name}'s number change?"
        context = f"You gave a different number for {name} from the one on their page."
        options = ["Keep the one on the page", "Use the new one", "Both are right"]
    elif reason == phone_numbers.ASK_CARD:
        question = f"Is this number {name}'s?"
        context = f"You gave this number for {name}, and another card in your Contacts holds it."
        options = [f"Not {name}'s", f"Yes, {name}'s"]
    else:
        question = f"Is this number the {name} on this page?"
        context = f"You gave a number for {name}, and more than one person can go by that name."
        options = [f"Not this {name}", f"Yes, this {name}"]
    return {"id": new.subject, "action": "divergence_nudge", "entity": {"name": name}, "predicate": new.predicate,
            "question": question, "conflict_context": context, "options": options,
            "source_episode": (new.source_episodes or [""])[-1], "trigger": "sleep/phone_number", "claim_id": new.id,
            "existing_claim_id": existing.id if existing is not None else None}


def _place_number(new: Claim, slot: list[Claim], settings, today: str, nudges: list[dict], audit: list[dict],
                  untimed=frozenset(), revised: dict[str, str] | None = None) -> Claim | None:
    """A person's number against what their page holds. **One number is one fact**: the same token reinforces, whoever
    said it and however it was written, so a restatement can never make two current numbers. A different one follows
    the person's own clause (`phone_numbers.read_line`): "her new number", "changed her number" closes the one it
    replaces; "work number", "also has" sits beside it; "her old number was" is history; anything else asks, and the new
    number waits closed on the page (`phone_numbers.ASKED`), so nothing reads it as current and saying it again does not
    ask twice. **An unclear line asks, it never closes.** Only the person's answer closes a number the person confirmed
    (the trust table's rule). ``revised`` (G104): a conversation that corrected itself is not a second opinion, so its
    new number replaces the one only its removed words said, with no question, and a reworded line keeps its number
    (Stage 3's ``revision_restated``). No model call."""
    tid = new.object
    said = str(_said(new, untimed) or new.valid_from or today)[:10]

    def by_this_revision(c: Claim) -> bool:
        return bool(revised and c.id in revised and revised[c.id] in (new.source_episodes or []))

    def restated(c: Claim) -> Claim:
        if by_this_revision(c):
            audit.append({"action": "revision_restated", "kept": c.id})
        return c

    twin = next((c for c in slot if c.id == new.id), None)
    if twin is not None:
        _merge_episodes(twin, new)
        twin.evidence.extend(e for e in new.evidence if e not in twin.evidence)
        return restated(twin)
    numbers = [c for c in slot if c.predicate == phone_numbers.PREDICATE]
    current = [c for c in numbers if open_(c)]
    same = next((c for c in current if phone_numbers.same_number(c.object, tid, settings)), None)
    kind = getattr(new, "number_change", phone_numbers.UNKNOWN)
    if same is not None:
        if same.object != tid:
            same.object = tid   # a number the page held in clear (written before this rule) stops holding digits
        if kind == phone_numbers.PAST and not is_human(same) and not by_this_revision(same):
            same.valid_to = said
            audit.append({"action": "number_past", "closed": same.id})
            return same
        _reinforce(same, new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
        return restated(same)
    corrected = [c for c in current if by_this_revision(c) and not is_human(c)]
    if len(corrected) == 1 and kind != phone_numbers.PAST:
        _close(corrected[0], by=_stamp_new(new, settings, today=today))
        slot.append(new)
        audit.append({"action": "revised", "closed": corrected[0].id, "by": new.id})
        return new
    earlier = [c for c in numbers if c.object == tid]
    asked = next((c for c in earlier if c.context in (phone_numbers.ASKED, phone_numbers.REFUSED)), None)
    if asked is not None:
        _merge_episodes(asked, new)
        return asked
    closed = next((c for c in earlier if c.valid_to and said <= str(c.valid_to)[:10]), None)
    if closed is not None:
        _merge_episodes(closed, new)      # said while it was the number: history, read again or read late
        return closed
    ask_why = getattr(new, "number_ask", None)
    if ask_why is None and earlier:
        kind = phone_numbers.UNKNOWN      # back to a number closed earlier: the person's line must say so, so ask
    if ask_why is None and kind == phone_numbers.PAST:
        _stamp_new(new, settings, today=today)
        new.valid_to = said
        slot.append(new)
        audit.append({"action": "number_past", "kept_closed": new.id})
        return new
    if ask_why is None and (not current or kind == phone_numbers.ADDITIONAL) and not earlier:
        slot.append(_stamp_new(new, settings, today=today))
        return new
    if ask_why is None and kind == phone_numbers.CHANGED:
        named = getattr(new, "number_replaces", None) or []
        if named:   # the person said which one ended: that one, or ask; never another that happens to be there
            matches = [c for c in current if phone_numbers.token_ids(c.object)
                       and phone_numbers.token_ids(c.object)[0] in named]
            target = matches[0] if len(matches) == 1 else None
        else:
            target = current[0] if len(current) == 1 else None
        if target is not None and not is_human(target):
            _stamp_new(new, settings, today=today)
            if _date_key(new.valid_from) < _date_key(target.valid_from):
                # Said before the number the page holds (a drain reads in any order): history, closed on arrival.
                new.valid_to, new.superseded_by = target.valid_from, target.id
                slot.append(new)
                audit.append({"action": "superseded_on_arrival", "kept": target.id, "closed": new.id})
                return new
            _close(target, by=new)
            slot.append(new)
            audit.append({"action": "supersede", "closed": target.id, "by": new.id})
            return new
    # The person's line does not say, several numbers could be the one replaced, or the person confirmed the one held.
    existing = current[-1] if current and ask_why is None else None
    _stamp_new(new, settings, today=today)
    new.context = phone_numbers.ASKED
    new.valid_to = said
    slot.append(new)
    nudges.append(_number_question(new, existing, ask_why or "change"))
    audit.append({"action": "number_asked", "asked": new.id})
    return new


def _adopt_value_attribute(new: Claim, slot: list[Claim]) -> None:
    """A stated value takes the predicate of the open value on its slot that names the same attribute in other words
    (``claims.same_value_attribute``) — the extractor reads each conversation alone, so "korean restaurants tried"
    and "number of korean restaurants tried" are one belief, and only one key lets the newer close the older."""
    if any(open_(c) and K(c) == K(new) for c in slot):
        return
    match = next((c for c in slot if open_(c) and is_value_claim(c) and c.subject == new.subject
                  and c.context == new.context and slot_observer(c) == slot_observer(new)
                  and same_value_attribute(c.predicate, new.predicate)), None)
    if match is not None:
        new.predicate = match.predicate


def _place_ending(new: Claim, ending: "predicates.Ending", slot: list[Claim], settings, today: str,
                  audit: list[dict], untimed=frozenset(),
                  ended_by: "Callable[[str], str | None] | None" = None,
                  ended_values: "frozenset[str]" = frozenset(),
                  elsewhere: "list[Claim]" = ()) -> "Claim | bool":
    """A claim whose label says a belief stopped being true (``predicates.build_endings_fn``; 2026-10-14).

    A multi-valued place ends only on evidence that it ended — this, a stated end (``claim_expiry``) or the
    person's own edit — never because another place was mentioned. Returns ``False`` when the label does not
    apply here (``left`` with no open place of that name: kept under its own label, so "left Lisbon" never
    becomes a job), else the claim the page keeps for it.

    * ``over`` — every open belief with the canonical predicate on this subject and object, in any context or
      observer, closes, dated when it was said and never before it opened (``_close_event``'s rule); an
      agent's word never closes the person's own (``is_human``), and an ending said before the belief was last
      said closes nothing (left, then went back) — both stay open, counted. The ending itself is kept as closed
      history (``valid_to = valid_from``) under the canonical predicate.
    * ``past`` — "worked at": an open belief on the same object is reinforced, never closed; with none open
      the claim is kept as closed history, never a current place.

    ``ended_by`` (``EndingFn.ended_by``, 2026-10-23): an ``over`` label also closes the open beliefs whose predicate
    the seed's ``also_ends`` ties to the canonical, or that qualify either with more words — "dropped Supabase" ends
    "uses for auth and data Supabase" and "depends on Supabase" too, under the same guards. Each keeps its own
    predicate. ``past`` reinforces only the canonical itself.

    No fold question is raised for either: the endings list is curated, not a guess.
    """
    canonical = ending.canonical

    def ends(c: Claim) -> bool:
        if c.predicate == canonical:
            return True
        return ending.mode == predicates.ENDING_OVER and ended_by is not None and ended_by(c.predicate) == canonical

    targets = [c for c in slot if open_(c) and c.subject == new.subject and ends(c)
               and same_object(c, new) and not is_event(c) and not is_record(c)]
    if ending.mode == predicates.ENDING_OVER and new.object_kind == "node":
        # G148 (2026-11-23): what was dropped may also be held as a value of the same thing ("implementation language:
        # Python" beside "written in Python"); a value whose whole literal names the dropped thing ends with it.
        targets += [c for c in slot if open_(c) and c.subject == new.subject and is_value_claim(c)
                    and sanitize_id(str(c.object or "")) == sanitize_id(str(new.object or "")) and c not in targets]
        # ... and one that carries it with more ("Python with Pillow"): `value_ended` asked the judge, with the ending's
        # own words, and only the ones it said this ending made out of date arrive here.
        targets += [c for c in slot if c.id in ended_values and open_(c) and c.subject == new.subject
                    and is_value_claim(c) and c not in targets]
    if ending.mode == predicates.ENDING_OVER and new.object_kind == "node":
        # 2026-11-24: ... and what rested on the thing that ended (`value_ended.scope_candidates`): a claim of this page
        # that was not a value, or a line on another page, which the judge said the ending made out of date.
        targets += [c for c in slot if c.id in ended_values and open_(c) and c.subject == new.subject
                    and not is_event(c) and not is_record(c) and c not in targets]
        targets += [c for c in elsewhere if c.id in ended_values and open_(c) and not is_event(c) and not is_record(c)
                    and c not in targets]
    if not targets and not (ending.synonym or new.predicate == canonical):
        return False
    if ending.mode == predicates.ENDING_PAST and targets:
        _reinforce(targets[0], new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
        return targets[0]
    new.predicate = canonical
    dup = next((c for c in slot if c.id == new.id), None) or _reread_twin(new, slot, ending=True)
    if dup is not None:
        # The same ending read again (a G104 re-read): one record, its sources merged.
        _merge_episodes(dup, new)
        return dup
    _stamp_new(new, settings, today=today)
    said = _said(new, untimed) or new.valid_from
    for t in targets:
        if is_human(t) and not is_human(new):
            audit.append({"action": "ending_shadowed_by_human", "kept": t.id, "by": new.id})
            continue
        if _date_key(said) < _date_key(_max_date(t.valid_from, _said(t, untimed))):
            audit.append({"action": "ending_older", "kept": t.id, "by": new.id})
            continue
        if _date_key(new.valid_from) > _date_key(today):
            # W7: an end still ahead ("my last day is a week from today") is a stated end, not a closing — a future
            # `valid_to` would hide the belief the day it was said. Expiry closes it on that day.
            t.expected_end = new.valid_from
            audit.append({"action": "ends_on", "kept": t.id, "by": new.id, "on": new.valid_from})
            continue
        _close_event(t, by=new)
        audit.append({"action": "ended", "closed": t.id, "by": new.id})
    new.valid_to = new.valid_from
    slot.append(new)
    return new


def _place_over(new: Claim, slot: list[Claim], settings, today: str, untimed=frozenset()) -> Claim | None:
    """A claim whose own stated end had passed when it was said (2026-12-22: a CV's "works at Acme, June to August 2024")
    is history whatever its verb: kept closed on that day, and never the same thing said again of an open belief said
    since, which is a later period (they went back). ``None``: not that, or the open belief was last said by that day,
    so this line is what ends it (`_reinforce` gives it the end, and expiry closes it)."""
    end = str(new.expected_end or "")[:10]
    if not end or new.object_kind != "node" or is_event(new) or is_human(new):
        return None
    if _date_key(end) >= _date_key(_said(new, untimed) or today):
        return None
    same = [c for c in slot if open_(c) and K(c) == K(new) and same_object(c, new) and not is_event(c) and not is_record(c)]
    if any(_date_key(_max_date(c.valid_from, _said(c, untimed))) <= _date_key(end) for c in same):
        return None
    twin = next((c for c in slot if c.id == new.id), None) or _reread_twin(new, slot)
    if twin is not None:
        _merge_episodes(twin, new)
        return twin
    _stamp_new(new, settings, today=today)
    new.valid_to = end
    slot.append(new)
    return new


def _on_other_pages(reconciled: dict[str, list[Claim]], page: str, ids: "frozenset[str]") -> list[Claim]:
    """The claims of ``ids`` held on pages other than ``page`` (the judge's scope asks reach another page's line)."""
    if not ids:
        return []
    return [c for sub, claims in reconciled.items() if sub != page for c in claims if c.id in ids]


def _onset_canonical(new: Claim, raw_label: str | None, onset_fn, subject_fn) -> str | None:
    """The canonical a start label writes ``new`` under ("joined" -> ``works-at``; ``predicates.build_onsets_fn``), or
    ``None``: no start label, already the canonical, or the subject's and object's pages are not the declared types
    (a page not there yet has no type, so it starts nothing — "<company> joined <a programme>" keeps its label)."""
    if onset_fn is None or new.object_kind != "node":
        return None
    hit = onset_fn(str(raw_label or new.predicate))
    if hit is None or hit.canonical == new.predicate:
        return None
    if not hit.fits(subject_fn(new.subject).entity_type, subject_fn(new.object).entity_type):
        return None
    return hit.canonical


def _job_for(claim: Claim, slot: list[Claim], canonical: str, at_id: str) -> Claim | None:
    """The job ``claim`` rests on (W7): the subject's ``canonical`` belief about the organisation ``at_id`` that was
    current the day ``claim`` began, else an open one, else the latest. A born-closed record (an ending, or "previously
    worked at" with nothing open) is history, never a premise."""
    jobs = [c for c in slot if c.subject == claim.subject and c.predicate == canonical
            and _norm_object(c.object) == _norm_object(at_id) and not is_event(c) and not is_record(c)
            and not (c.valid_to is not None and c.valid_to == c.valid_from)]
    if not jobs:
        return None
    day = _date_key(claim.valid_from)
    covering = [c for c in jobs if _date_key(c.valid_from) <= day and (c.valid_to is None or day <= c.valid_to)]
    return (covering or [c for c in jobs if open_(c)] or [max(jobs, key=lambda c: _date_key(c.valid_from))])[0]


def link_premises(pairs: list[tuple[Claim, str]], reconciled: dict[str, list[Claim]],
                  depends_on: Callable[[str], str | None]) -> None:
    """W7 (2026-10-23): a working relationship said with the organisation it belongs to ("reports to Dana" at Acme)
    names the subject's job there in ``premises``, so it closes with that job (:func:`close_dependents`). Run after a
    pass has placed every claim: the job may be read after the relationship in one batch. Nothing is guessed — a
    relationship with no organisation, or none the subject holds a job at, names no premise."""
    for claim, at_id in pairs:
        canonical = depends_on(claim.predicate)
        if not canonical or not at_id:
            continue
        job = _job_for(claim, reconciled.get(claim.subject, []), canonical, at_id)
        if job is not None and job.id not in claim.premises:
            claim.premises.append(job.id)


def close_dependents(slot: list[Claim], depends_on: Callable[[str], str | None], today: str,
                     audit: list[dict] | None = None, untimed=frozenset()) -> list[str]:
    """W7 (2026-10-23): close each open relationship whose ``premises`` name a job on the same subject that has
    ended — closed, or its stated end passed — on the job's own last day, the way ``also_ends`` closes a tool's
    other uses. Only a predicate the seed's ``dependents`` list for that job's canonical; never one said after the
    job ended (it is news); never the person's own claim when an agent's word ended the job (``is_human``). Nothing
    is superseded: nothing replaced it. Returns the closed ids."""
    by_id = {c.id: c for c in slot}
    closed: list[str] = []
    for dep in slot:
        if not open_(dep) or not dep.premises or is_event(dep) or is_record(dep):
            continue
        canonical = depends_on(dep.predicate)
        if not canonical:
            continue
        for pid in dep.premises:
            job = by_id.get(pid)
            if job is None or job.subject != dep.subject or job.predicate != canonical:
                continue
            end = job.valid_to
            if end is None:
                stated = stated_end(job)
                end = stated if stated and stated < today else None
            if not end:
                continue
            # Who ended the job: the claim that closed it, else the job itself (its own stated end). A closer that
            # is not on the page is unknown, so the person's own relationship stays.
            closer = by_id.get(job.superseded_by) if job.superseded_by else job
            if is_human(dep) and (closer is None or not is_human(closer)):
                if audit is not None:
                    audit.append({"action": "dependent_shadowed_by_human", "kept": dep.id, "job": job.id})
                break
            if _date_key(_said(dep, untimed) or dep.valid_from) > _date_key(end):
                if audit is not None:
                    audit.append({"action": "dependent_said_after", "kept": dep.id, "job": job.id})
                break
            dep.valid_to = _max_date(end, dep.valid_from)
            closed.append(dep.id)
            if audit is not None:
                audit.append({"action": "dependent_ended", "closed": dep.id, "job": job.id})
            break
    return closed


def reconcile_stage3(
    incoming_claims: list[Claim],
    existing_claims_by_subject: dict[str, list[Claim]],
    settings,
    *,
    cardinality_fn: CardinalityFn | None = None,
    endings_fn: "predicates.EndingFn | None" = None,
    now_date: str | None = None,
    decay_class_fn: DecayClassFn | None = None,
    subject_fn: SubjectFn | None = None,
    decay: bool = True,
    revised: dict[str, str] | None = None,
    redated: dict[str, str] | None = None,
    ended_values: dict[str, set[str]] | None = None,
    revising: dict | None = None,
    replaced: dict[str, set[str]] | None = None,
) -> tuple[dict[str, list[Claim]], list[dict], list[dict]]:
    """Trust-gated invalidate-and-supersede over claims. Nothing deleted.

    ``revised``: :func:`_place_claim`'s — the claims an edited conversation stopped saying (G104). ``redated``: its
    claims an edited conversation now dates differently (G104 slice 3, review). ``revising``: ``{episode id:
    episode_revision.Revision}``, the revisions read in this pass that may close (:func:`_edited_back`). ``ended_values``: ``{ending claim id:
    {value claim ids}}`` — values the judge said that ending made out of date (`value_ended`); :func:`_place_ending`
    closes them with the link, on the same guards. ``replaced``: ``{claim id: {ids of older claims it took the place of}}``,
    said by the words and by every answer (`replaced_relations.plan`); closed once every claim is placed.

    ``decay=False`` skips ``_decay_claims`` only (a drain's batches before the
    last; see ``sleep_drain``).

    Args:
        incoming_claims: Stage 1+2 output — fully routed (subject-id, normalized
            predicate). Each claim may carry a ``predicate_raw`` attribute (the
            pre-normalization label) so an auto-fold emits the mandatory audit nudge.
        existing_claims_by_subject: parsed from each page's ``claims`` block.
        settings: carries ``memory_path`` (for the cardinality map),
            ``litellm_model`` (authored_by), ``archive_threshold`` /
            ``decay_nudge_threshold``.
        cardinality_fn: ``predicate -> is_single_valued``. Defaults to the
            ``_predicates.yaml`` cardinality oracle for ``settings.memory_path``.
        endings_fn: ``label -> (canonical, over|past) | None`` — the labels
            that say a belief stopped being true (:func:`_place_ending`).
            Defaults to ``predicates.build_endings_fn`` for the bank.
        now_date: decay reference date (ISO); defaults to today.
        decay_class_fn: ``subject_id -> DecayClass``, multiplying each claim's
            decay by its subject entity's class (G66). Defaults to the
            filesystem lookup for ``settings.memory_path``; an evergreen subject
            means its claims never decay.
        subject_fn: ``subject_id -> SubjectDecay`` (G147) — the subject's
            per-type pace and kept weeks; defaults to
            ``decay_policy.subject_lookup`` for ``settings.memory_path``, or
            ``NEUTRAL_SUBJECT`` for every subject when there is no bank path.

    Returns ``(reconciled_by_subject, nudges, audit)``. ``nudges`` carries
    ``conflict_nudge`` / ``divergence_nudge`` / ``normalization_audit`` records in
    the inbox-generator change shape; ``audit`` carries ``supersede`` / ``rejected``
    bookkeeping (never user-facing, surfaced in the commit/logs).
    """
    today = now_date or str(date.today())
    if cardinality_fn is None:
        cardinality_fn = _default_cardinality_fn(settings)
    memory_path = getattr(settings, "memory_path", None)
    if endings_fn is None:
        endings_fn = predicates.build_endings_fn(memory_path)
    if subject_fn is None:
        # No bank path, no page to read: every subject is neutral. Never "." —
        # this module does not resolve a bank from the process's cwd (R-FD13).
        subject_fn = (decay_policy.subject_lookup(memory_path) if memory_path
                      else (lambda _sid: decay_policy.NEUTRAL_SUBJECT))
    if decay_class_fn is None:
        # One parse per subject: the class is the subject reader's own column.
        decay_class_fn = lambda sid: subject_fn(sid).decay_class  # noqa: E731

    if memory_path:
        # A watermark a decay pass moved without touching its page (`claim_watermarks`): every door reads the same date.
        from api.services import claim_watermarks

        claim_watermarks.apply(memory_path, (c for claims in existing_claims_by_subject.values() for c in claims))
    reconciled: dict[str, list[Claim]] = {
        sub: list(claims) for sub, claims in existing_claims_by_subject.items()
    }
    nudges: list[dict] = []
    audit: list[dict] = []
    referenced_subjects: set[str] = set()
    # (raw_slug, canonical) -> the raw label first seen and every claim kept for it
    folds: dict[tuple[str, str], dict] = {}
    # G141 rule 1: an existing happening absorbs at most one incoming claim per
    # pass, so two distinct happenings quoting one sentence never collapse.
    absorbed: set[str] = set()

    # A memory export entry says nothing about when (`episode_time`): read once for the pass.
    untimed = episode_time.untimed_ids(memory_path)
    depends_on = getattr(endings_fn, "depends_on", None)
    onset_fn = getattr(endings_fn, "onset", None)
    premise_pairs: list[tuple[Claim, str]] = []
    # G245 (ruling 80, Track 2c): what saves alone say about a page is bounded (`saves_bounded`) — read lazily, only
    # for a claim somebody else's observer holds, so a pass with none pays nothing.
    saves = saves_bounded.for_bank(memory_path) if memory_path else None
    from_saves: set[str] = set()   # the subjects a save-only claim was placed on this pass
    # G104 (review 6): the claims the revisions read now state, by id, before any is placed (`_edited_back`).
    said_now = (frozenset(c.id for c in incoming_claims if set(c.source_episodes or []) & set(revising))
                if revising else frozenset())
    landed: dict[str, Claim] = {}   # incoming claim id -> the claim its page keeps for it (read by ``replaced``)
    for new in incoming_claims:
        new_id = new.id
        sub = new.subject
        referenced_subjects.add(sub)
        # Age counts from when it was said (owner ruling 2026-10-09; mirrors the
        # entity engine in `conflict_resolver.resolve_and_prune`): a claim minted
        # from a dated conversation is charged nothing before it was said, and the
        # decay pass charges the silence between then and `recorded_at` — the day
        # Cicada read it — in full. Without a dated conversation (an agent's live
        # write, a memory export entry) its clock starts today, as before. Set
        # before any branch, so every path that stores `new` carries it.
        new.decayed_through = _max_date(new.decayed_through, _said(new, untimed) or today)
        slot = reconciled.setdefault(sub, [])

        if new.valid_to and new.superseded_by and not is_event(new):
            # Closed while it waited under its name (`replaced_relations`, G289): it reaches its page as the history it is.
            if all(c.id != new.id for c in slot):
                slot.append(new)
            continue

        if is_event(new):
            # G141 §5.1: an event has its own rules (span identity, the
            # milestone slot, settles) — the K table would read two milestones
            # of one project as a conflict.
            reconcile_events(new, slot, settings, today=today, nudges=nudges, audit=audit, absorbed=absorbed)
            continue

        if phone_numbers.is_number_claim(new):
            # Ruling 55: a number has its own table — several can be true, and only the person's words close one.
            _place_number(new, slot, settings, today, nudges, audit, untimed, revised=revised)
            continue

        # Mandatory normalization-audit nudge on any auto-folded predicate.
        # G98/G115: a fold is a label mapped onto a DIFFERENT predicate. The
        # label's own slug is the normalizer's keep-as-is fallback ("uses
        # dataset" -> "uses-dataset"), a formatting change, never a question.
        # One question per pair, raised after the pass so it names every claim
        # the pages keep for it — a reinforced restatement keeps the OLD id.
        raw_label = getattr(new, "predicate_raw", None)
        started = _onset_canonical(new, raw_label, onset_fn, subject_fn)
        if started is not None:
            # "joined Acme" is a job at Acme (2026-10-27): written under the canonical, with no fold question (the
            # list is curated), and placed like any other claim of it — a start never closes another place.
            audit.append({"action": "started", "claim": new.id, "as": started})
            new.predicate = started
            raw_label = None
        ending = endings_fn(str(raw_label or new.predicate))
        ended_by = getattr(endings_fn, "ended_by", None)
        scoped = frozenset((ended_values or {}).get(new.id, ()))
        if ending is not None and _place_ending(new, ending, slot, settings, today, audit, untimed, ended_by, scoped,
                                                _on_other_pages(reconciled, sub, scoped)) is not False:
            continue
        if ending is None and _place_over(new, slot, settings, today, untimed) is not None:
            audit.append({"action": "over_when_said", "claim": new.id})
            continue
        if saves is not None and str(new.observer or "").startswith("external:") and saves_bounded.is_save_only(new, saves):
            # What two authors say alike is one fact with both their sources, not one claim per author (a claim's slot
            # is keyed by its observer): the first author's claim takes the second's evidence.
            twin = saves_bounded.fold_target(new, slot, saves)
            if twin is not None:
                _reinforce(twin, new, getattr(settings, "memory_path", None), today=today, untimed=untimed)
                audit.append({"action": "save_folded", "kept": twin.id, "dropped": new.id})
                from_saves.add(sub)
                continue
            from_saves.add(sub)
        # A predicate an ending also ends (`also_ends`, or a qualified label) reads that canonical's departures.
        canonical = (ended_by(new.predicate) if ended_by else None) or new.predicate
        over = getattr(endings_fn, "over", {}).get(canonical, frozenset())
        kept = _place_claim(new, slot, settings, today, cardinality_fn, nudges, audit, untimed, over, canonical,
                            revised=revised, redated=redated, revising=revising, said_now=said_now)
        if replaced and kept is not None:
            landed[new_id] = kept
        if (revised and kept is not None and kept is not new and kept.id in revised
                and revised[kept.id] in (new.source_episodes or [])):
            # G104: the revision said a marked claim again — whatever its evidence (an unlocatable quote is a
            # `reasoning` entry `_reinforce` drops for a conversation already cited, R8). It is kept, never withdrawn.
            audit.append({"action": "revision_restated", "kept": kept.id})
        if kept is not None and getattr(new, "premise_at", None):
            premise_pairs.append((kept, new.premise_at))
        if raw_label:
            raw_slug = predicates._slugify_predicate(str(raw_label))
            if raw_slug and raw_slug != new.predicate:
                entry = folds.setdefault((raw_slug, new.predicate), {"raw": str(raw_label), "kept": []})
                if kept is not None and all(k is not kept for k in entry["kept"]):
                    entry["kept"].append(kept)

    if replaced:
        from api.services import replaced_relations

        replaced_relations.close(replaced, landed, reconciled, audit, lambda c: _said(c, untimed), memory_path)

    for sub, slot in reconciled.items():
        for c in slot:
            if decay and c.read_late:
                # Restatements read late, in this batch or an earlier one of the drain: placed now, at the final pace.
                pending, c.read_late = c.read_late, None
                _place_on_time(c, sub, pending, settings, decay_class_fn, subject_fn, untimed, today)
            if getattr(c, "_lift_check", False):
                delattr(c, "_lift_check")
                if c.faded_by_age:
                    _lift_to_repeat_floor(c, sub, settings, decay_class_fn, subject_fn, untimed, today)

    for sub in sorted(from_saves):
        # At most `MAX_OPEN_CLAIMS` open claims on a page rest on saves alone: the oldest by the post's own day are
        # closed (never deleted; git holds them), and the count rides the run's report.
        for c in saves_bounded.cap(reconciled.get(sub, []), saves, today=today):
            audit.append({"action": "save_capped", "closed": c.id})

    if depends_on is not None:
        # W7: a working relationship closes with the job it rests on — linked once every claim is placed.
        link_premises(premise_pairs, reconciled, depends_on)
        for sub in referenced_subjects:
            close_dependents(reconciled.get(sub, []), depends_on, today, audit, untimed)

    for (_raw_slug, canonical), entry in folds.items():
        if entry["kept"]:   # nothing stored under the fold (rejected, or a conflict asked) — nothing to ask
            nudges.append(_normalization_audit_nudge(entry["raw"], canonical, entry["kept"][0], entry["kept"][1:]))

    if decay:
        _decay_claims(reconciled, referenced_subjects, settings, nudges, today, decay_class_fn, subject_fn,
                      untimed=untimed)
    return reconciled, nudges, audit


# --------------------------------------------------------------------------- #
# decay (§7) — per-epistemic × source_trust; lowers confidence only
# --------------------------------------------------------------------------- #


def _max_date(left: str | None, right: str | None) -> str | None:
    """The later of two ISO date/date-time strings; either may be missing."""
    candidates = [str(c)[:10] for c in (left, right) if c]
    return max(candidates) if candidates else None


def _defer_on_time(c: Claim, said: str, confidence: float) -> None:
    """Note a restatement said on ``said`` and read late (``Claim.read_late``): the decay pass places it
    (:func:`_place_on_time`) at the drain's final pace — nothing is charged mid-drain."""
    entry = [str(said)[:10], float(confidence)]
    pending = list(c.read_late or [])
    if entry not in pending:
        pending.append(entry)
    c.read_late = pending


def _place_on_time(c: Claim, subject: str, pending, settings, decay_class_fn, subject_fn, untimed,
                   today: str) -> None:
    """A restatement read late counts as if Cicada had read it the day it was said (owner 2026-10-16, mirrors a
    page's ``conflict_resolver._revive_on_time`` and its settle): the restatement's confidence on that day, less the
    silence since (``decay_policy.on_time``: proven silence floored for a repeat, live silence in full), through the
    claim's watermark plus at most one pass of live silence. Only raises. A claim the restatement leaves below the
    question line, heard late, is ``faded_by_age`` — never asked; one it takes back above the line is asked like any
    claim."""
    multiplier = max(0.0, fact_multiplier(c, subject, decay_class_fn, subject_fn))
    alpha, floor = decay_policy.spacing_params(settings)
    rate = claim_rate(c, subject_fn(subject), multiplier, untimed=untimed, alpha=alpha, floor=floor)
    nudge = float(getattr(settings, "decay_nudge_threshold", 0.4) or 0.4)
    heard_in = decay_policy.conversations(_said_refs(c), untimed=untimed)
    day = str(today)[:10]
    # The watermark plus at most one pass of live silence (ruling 1) — what a pass would charge from here.
    through = decay_policy.through_day(c.decayed_through, day, MAX_DECAY_DAYS_PER_CYCLE).isoformat()
    best, best_said = None, None
    for said, confidence in pending:
        lifted = decay_policy.on_time(confidence, rate, said, c.recorded_at, through,
                                      conversations=heard_in, nudge_threshold=nudge)
        if lifted is not None and (best is None or lifted > best):
            best, best_said = lifted, said
    if best is not None and best > c.confidence:
        c.confidence = best
        c.decayed_through = through
        setattr(c, "_placed", True)   # this pass's live silence is in it (ruling 1): not charged again
        if best >= nudge:
            c.faded_by_age = None   # back above the line on the person's words: asked like any claim
        elif decay_policy.heard_late(best_said, day) and not c.faded_by_age:
            c.faded_by_age = day   # its age carried it below the line: fades quietly


def _lift_to_repeat_floor(c: Claim, subject: str, settings, decay_class_fn, subject_fn, untimed, today: str) -> None:
    """A claim its age faded (``faded_by_age``) that an older restatement, read in a later run, makes a repeat:
    where both read in one run would have left it — the repeat floor less the live silence charged since its age
    was settled — when that is higher. Only raises."""
    if decay_policy.conversations(_said_refs(c), untimed=untimed) < 2:
        return
    multiplier = fact_multiplier(c, subject, decay_class_fn, subject_fn)
    if multiplier <= 0:
        return
    alpha, floor = decay_policy.spacing_params(settings)
    rate = claim_rate(c, subject_fn(subject), multiplier, untimed=untimed, alpha=alpha, floor=floor)
    try:
        since = date.fromisoformat(str(c.faded_by_age)[:10])
        day = date.fromisoformat(str(today)[:10])
    except ValueError:
        return
    nudge = float(getattr(settings, "decay_nudge_threshold", 0.4) or 0.4)
    # Live silence from the day its age was settled to today, as for a page.
    lifted = decay_policy.proven_floor(nudge) - rate * max(0, (day - since).days) / 7.0
    if lifted > c.confidence:
        c.confidence = lifted
        c.decayed_through = day.isoformat()


def claim_rate(c: Claim, about, multiplier: float, *, untimed=frozenset(),
               alpha: float = decay_policy.SPACING_ALPHA, floor: float = decay_policy.SPACING_FLOOR) -> float:
    """A claim's weekly fade: per-epistemic base x source trust x the subject's class (G66) x the subject's
    per-type pace x spacing over the weeks it was said in (G147, R-FD4)."""
    base = _DECAY_BASE.get(c.epistemic, 0.02)
    factor = _DECAY_FACTOR.get(c.source_trust, 1.0)
    spacing = decay_policy.stability(
        decay_policy.claim_mention_weeks(c, about.kept_on, untimed=untimed), alpha=alpha, floor=floor
    )
    return base * factor * multiplier * about.type_multiplier * spacing


def fact_multiplier(c: Claim, subject: str, decay_class_fn, subject_fn) -> float:
    """The class multiplier ONE FACT fades by (ROR-129): its own class when it has one, else its page's; an evergreen
    page that is not media lends ``active``; a media page's facts never fade (`decay_policy.fact_class`)."""
    about = subject_fn(subject)
    return decay_policy.fact_multiplier(c.decay_class, c.class_by, decay_class_fn(subject), about.entity_type)


def claim_silence(c: Claim, today: date, cap_days: int, *, untimed=frozenset()) -> decay_policy.Silence | None:
    """The silence one pass charges a claim (``decay_policy.silence``): from the later of when it was last said and
    its watermark; proven silence up to ``recorded_at`` (the day Cicada read it) in full, live silence capped.
    A claim with no dated conversation keeps its old anchor — ``recorded_at``, else ``valid_from`` — live only."""
    said = _said(c, untimed)
    if said is None:
        return decay_policy.silence(c.recorded_at or c.valid_from, c.decayed_through, None, today, cap_days)
    return decay_policy.silence(said, c.decayed_through, c.recorded_at, today, cap_days)


def _decay_claims(
    reconciled: dict[str, list[Claim]],
    referenced_subjects: set[str],
    settings,
    nudges: list[dict],
    today: str,
    decay_class_fn: DecayClassFn,
    subject_fn: SubjectFn,
    *,
    untimed=None,
) -> None:
    nudge_threshold = float(getattr(settings, "decay_nudge_threshold", 0.4) or 0.4)
    alpha, floor = decay_policy.spacing_params(settings)
    # A memory export entry restates a claim without the claim coming up (`episode_time`).
    if untimed is None:
        untimed = episode_time.untimed_ids(getattr(settings, "memory_path", None))
    today_date = date.fromisoformat(today[:10])

    for subject, claims in reconciled.items():
        # A subject this pass read is not silent: its claims are charged only the
        # silence their own conversations prove (last said -> the day Cicada read
        # it), never live silence — the clock starts today.
        cap = 0 if subject in referenced_subjects else MAX_DECAY_DAYS_PER_CYCLE
        # G147: the subject's per-type pace (the person's choice, R-FD5) and its
        # "keep" weeks — read once per subject, like the class above.
        about = subject_fn(subject)
        page_class = decay_class_fn(subject)
        # ROR-129: a page that never fades (evergreen) still has facts that do, by their own class — but it never
        # raises the page-level "No recent mentions" question: a long-term fact asks about itself (`still_questions`).
        quiet_page = page_class is DecayClass.evergreen
        for c in claims:
            if not open_(c) or is_event(c):
                # Closed claims are history; events are asked about (the G141
                # follow-up), never faded (R-PJ12).
                continue
            multiplier = decay_policy.fact_multiplier(c.decay_class, c.class_by, page_class, about.entity_type)
            if multiplier <= 0:
                # Never fades (a kept or evergreen fact, a media page's fact, a fact not yet read for a class on a page
                # that never fades). A fact evergreen by its OWN class has its clock held at when it was said, never
                # the day it was read, so a fact the person later lets fade is charged its real age. The others are
                # left byte for byte (no churn on a media page or an unread owner page).
                if decay_policy.coerce(c.decay_class) is DecayClass.evergreen:
                    said = _said(c, untimed)
                    if said is not None and c.decayed_through != said:
                        c.decayed_through = said
                if getattr(c, "_placed", False):
                    delattr(c, "_placed")
                continue
            if getattr(c, "_placed", False):
                delattr(c, "_placed")
                continue   # placed on its day this pass, its live silence included
            # G85 §2 / Wave-1 1.1 + 1.8: charged from the watermark, so an interval
            # is charged exactly once; live silence capped at MAX_DECAY_DAYS_PER_CYCLE
            # with the watermark advancing only by what was charged (TODO ruling 1).
            owed = claim_silence(c, today_date, cap, untimed=untimed)
            if owed is None:
                owed = decay_policy.Silence(0, 0, today_date)
            if cap == 0 and owed.days == 0:
                continue  # read this pass, nothing proven: untouched, as before
            if quiet_page and owed.proven_days == 0 and owed.live_days < FACT_CHARGE_MIN_DAYS:
                # Git size (ROR-129, measured): a fact on a page that never fades is charged once a week, not nightly.
                # Ruling 1 caps a pass's live silence at one week, so the total is the same; the bytes are not — a
                # nightly pass rewrote every line of the owner's ledger (9.8 MB packed a quarter against 1.5 MB).
                # The watermark stays where it was, so the days are owed, not lost.
                continue
            rate = claim_rate(c, about, multiplier, untimed=untimed, alpha=alpha, floor=floor)
            if rate > 0 and owed.days > 0:
                # One-offs fall freely; a claim restated across 2+ conversations floors where a page would
                # (owner 2026-10-09) — proven silence alone never takes it under the archive line.
                new_conf = decay_policy.charge(
                    c.confidence, rate, owed, nudge_threshold=nudge_threshold,
                    conversations=decay_policy.conversations(_said_refs(c), untimed=untimed))
                # Faded by its age (heard late, and this pass's proven silence took it below the question
                # line): marked, it fades quietly from here. A question fires only when live silence carries
                # a claim across 0.4 (`decay_policy.asks`).
                newly = (not c.faded_by_age and owed.proven_days > 0 and new_conf < nudge_threshold
                         and decay_policy.heard_late(_said(c, untimed), c.recorded_at))
                asks = not newly and decay_policy.asks(c.confidence, new_conf, nudge_threshold,
                                                       faded_by_age=c.faded_by_age)
                if newly:
                    c.faded_by_age = owed.watermark.isoformat()
                if new_conf != c.confidence:
                    c.confidence = new_conf
                    # Decay never closes a claim and never touches a human
                    # claim's validity — it only lowers the retrieval weight
                    # + may nudge.
                    if asks and not quiet_page:
                        nudges.append({
                            "id": subject,
                            "action": "decay_nudge",
                            "entity": {"name": _entity_name(c)},
                            "new_confidence": new_conf,
                            "claim_id": c.id,
                            "source_episode": (c.source_episodes or [None])[-1],
                            "trigger": "sleep/decay",
                        })
            # Stamp the watermark regardless of whether `amount` moved
            # anything this pass — the next pass must measure from here.
            c.decayed_through = owed.watermark.isoformat()


# --------------------------------------------------------------------------- #
# cardinality oracle (§5) — _predicates.yaml first, conservative default
# --------------------------------------------------------------------------- #


def _default_cardinality_fn(settings) -> CardinalityFn:
    memory_path = getattr(settings, "memory_path", None)
    base = predicates.build_cardinality_fn(memory_path)
    # G141 R-PJ5: event cardinality lives in code — a bank's stale
    # `_predicates.yaml` must never make `happened` single-valued.
    return lambda p: False if event_cardinality(p) else base(p)
