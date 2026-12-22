"""M5f — the claim layer wired LOAD-BEARING into the live Sleep cycle.

This module is the **additive orchestration seam** that makes the claim core
(built + unit-tested in M5a/M5b/M5e) actually load-bearing during a real Sleep
cycle. It layers ON TOP of the legacy entity-extraction + ``conflict_resolver``
entity path — that path keeps working untouched; claims are reconciled and
written *in addition*, into the same editable entity pages.

Pipeline (called once from ``sleep_cycle.run`` after the entity path has written
its pages, so create-pages exist to host the ```claims block):

1. **Stage 1 (emit).** Project the Stage-1 extraction output into perspectival
   ``Claim`` objects via :func:`entity_extractor.entities_to_claims`
   (observer=agent, context=general, epistemic=explicit,
   source_trust=agent_extracted, origin propagated from the episode). Manual /
   clarification claims may be injected via ``extra_claims`` (already stamped
   ``user_stated`` + a human origin upstream).

2. **Stage 3 (reconcile).** Parse the existing in-page ```claims blocks, then run
   :func:`claim_reconciler.reconcile_stage3` — mechanical, trust-gated
   invalidate-and-supersede. **No agent claim ever closes a human claim** (the
   trust invariant holds end-to-end in the live cycle, not just in unit tests).
   Auto-folded predicates emit the mandatory ``normalization-audit`` nudge;
   per-epistemic×trust decay runs here.

3. **Stage 5 (write).** Write the reconciled claims back INTO each entity page via
   :func:`claims.write_claims`, which preserves all surrounding human prose
   verbatim (round-trip invariant). Each endpoint is keyed through Stage 2's
   ``name_to_id`` (G141 PJ-0), so a claim lands on the page its edge does, and
   "the user" lands on the ``owner: true`` page. A subject that still has no
   page is NOT written — the promotion model owns page creation — and this
   cycle marks its episode processed, so nothing extracts those claims again.
   So they are HELD with the subject's pending entity (G141 PJ-0b, ruled
   2026-09-23 as DECIDE (c); :func:`hold_page_less`), and released — first,
   through Stage 3 like any claim — in the cycle whose Stage 5 gave the name a
   page. What cannot be held is counted (``claims_page_less``).

The reconciliation nudges (``conflict_nudge`` / ``divergence_nudge`` /
``normalization_audit`` / ``decay_nudge``) are returned in the inbox-generator
change shape so ``sleep_cycle`` can fold them into the inbox alongside the legacy
entity-path nudges. The claim-derived graph edges + claims index are rebuilt by
the existing Stage 5.7 / index steps in ``sleep_cycle`` (which already read the
in-page blocks this module just wrote).
"""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Callable

from loguru import logger

from api.services import (claim_reads, claim_watermarks, decay_held, episode_revision, markdown_parser, owner_identity, pending_store, phone_numbers,
                          replaced_relations, revision_pairs, saves_bounded, telemetry, value_alignment, value_ended)
from api.services.claim_reconciler import reconcile_stage3
from api.services.claims import Claim, is_event, parse_claims, route_values_to_their_thing, write_claims
from api.services.entity_extractor import entities_to_claims
from api.services.entity_resolver import HELD_ENDPOINT, endpoint_id
from api.services.id_utils import bank_file, sanitize_id
from api.services import revision_support as revision_support_mod
from api.services.pending_store import HoldOutcome, Release

#: What Stage 1 writes for an endpoint that IS the person (G169: one closed,
#: language-aware set, ``owner_identity.SELF_REFERENCES``, shared with Stage 2).
#: Only onto a page marked ``owner: true`` (R-PJ17, R-CS2); whatever still
#: misses is counted, and G141's M3 reads the count.
OWNER_SURFACES = owner_identity.SELF_REFERENCES

#: G141 PJ-0b (R-HP2): the ids the owner surfaces key to when no owner page
#: exists. Never held — R-CS2 never invents a `user` page, and a pending
#: "User" line (Stage 1 listing the person as an entity) must not collect the
#: person's claims and hand them to a page named after a pronoun.
_OWNER_SLUGS = frozenset(sanitize_id(s) for s in OWNER_SURFACES)


def _retire_replaced(frontmatter, body: str, before, after) -> str:
    """A value this write replaced leaves Key Facts for History (`replaced_facts`, owner 2026-11-07); the claims are
    already in ``body`` and a failure here costs nothing."""
    try:
        from api.services import replaced_facts

        return replaced_facts.retire(frontmatter, body, before, after)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"replaced-fact move skipped for a page: {type(e).__name__}")
        return body


def _owner_page_id(existing_entities: list[dict] | None, memory_path: Path, settings) -> str | None:
    """The bank's ``owner: true`` page (``owner_identity.owner_page_id``)."""
    return owner_identity.owner_page_id(existing_entities, memory_path, settings)


def subject_resolver(name_to_id: dict[str, str] | None, owner_id: str | None,
                     refs: owner_identity.SelfReferences | None = None) -> Callable[[str], str]:
    """G141 PJ-0 (R-PJ17, R-CS1): the page id a claim endpoint's raw name keys to.

    The owner surfaces first (only when an owner page exists), then Stage 2's
    own map through ``entity_resolver.endpoint_id`` — the rule its edges use —
    then ``sanitize_id``, the pre-PJ-0 key. Stage 2's decisions carry over
    whole, its fuzzy merges included (R-CS5)."""
    table = dict(name_to_id or {})
    # G169: the qualified decision (``owner_identity.SelfReferences``); without one,
    # every spelling is a speaker reference (no page or entity reserves it).
    decision = refs if refs is not None else owner_identity.SelfReferences(owner_id)

    def resolve(name: str) -> str:
        if owner_id and decision.is_speaker(name):
            return owner_id
        key = (name or "").strip().lower()
        if table.get(key) == HELD_ENDPOINT:
            # Stage 2 held this name although a page bears it (2026-10-27): never that page by name. A subject no page
            # and no pending line has, so its claims count as page-less (`hold_page_less`).
            return f"{HELD_PREFIX}{sanitize_id(name)}"
        return endpoint_id(key, table) or sanitize_id(name)

    return resolve


def hold_page_less(offers: dict[str, list[Claim]], memory_path: Path, *,
                   reserved: frozenset[str] = frozenset()) -> dict[str, HoldOutcome]:
    """G141 PJ-0b — hold what Sleep heard about a name that has no page yet.

    The owner ruled (G141 DECIDE (c), 2026-09-23; R-PJ17) that an unpromoted
    subject's claims wait WITH its pending entity and are written when it is
    promoted. ``offers`` maps each page-less subject id to this cycle's Stage-1
    claims on it; each goes to the pending line whose slug is that id
    (``pending_store.hold``, R-HP2) — the id Stage 2's promotion writes, so a
    held claim lands where the page will be.

    Never held, and so counted as ``claims_page_less`` exactly as PJ-0 did:
    - a subject with no pending line (Stage 1 named the endpoint differently
      from the entity, or never listed it) — no fuzzy match over pending names;
    - the owner surfaces (``_OWNER_SLUGS``, R-CS2) — unless a non-person page or
      entity holds that name (``reserved``: the company "Yo" waits like any name, G169);
    - a claim already closed in its own batch — Stage 3 never tests an incoming
      claim's own validity (``reconcile_stage3``'s ``same_key_open``), so a
      closed claim released later could close an open one;
    - an event (``is_event``) — only ``progress.py`` writes those (G141 §5.1).

    One read and at most one write of the store per cycle (R-HP10). Returns
    ``{subject: HoldOutcome(held, capped)}`` for every subject offered."""
    eligible = {
        subject: [c for c in claims if c.valid_to is None and not is_event(c)]
        for subject, claims in offers.items()
        if subject not in _OWNER_SLUGS or subject in reserved
    }
    outcomes = pending_store.hold(memory_path, eligible)
    return {subject: outcomes.get(subject, HoldOutcome(0, 0)) for subject in offers}


def _release_target(name_to_id: dict[str, str] | None) -> Callable[[str, str], str]:
    """G141 PJ-0b (R-HP5): where a pending line's held claims go — Stage 2's own
    EXACT verdict on that name this cycle (a promotion keys it to its slug, a
    ``same`` match to the page it matched, a page named the same to that page),
    else the claims' own subject. Never fuzzy: a verdict Stage 2 did not reach
    is not invented here."""
    table = {str(k): str(v) for k, v in (name_to_id or {}).items()}

    def target(name: str, subject: str) -> str:
        hit = table.get((name or "").strip().lower())
        if hit == HELD_ENDPOINT:
            return f"{HELD_PREFIX}{subject}"   # held again this cycle: its claims stay with the line (no such page)
        return hit or subject

    return target


def _releases(
    memory_path: Path, name_to_id: dict[str, str] | None, existing_by_subject: dict[str, list[Claim]],
    decided: list[str] | None = None,
) -> tuple[list[Release], list[Claim], dict[str, list[str]]]:
    """G141 PJ-0b (R-HP5, R-HP6, R-HP8): the held claims whose name has a page now,
    read WITHOUT touching the store — the lines leave only after the write
    succeeded (R-HP4). Returns ``(releases, claims for Stage 3, credit)``. A
    claim already on its target page is not offered again: a store removal
    that failed after a good write must not have the person asked about their
    own claim. ``credit`` maps each target page to the episodes its claims
    were heard in. A store that cannot be read releases nothing this cycle."""
    try:
        releases = pending_store.ready(memory_path, _release_target(name_to_id), decided or ())
    except Exception as e:  # noqa: BLE001 - a hold is never worth the cycle's claims
        logger.warning(f"pending-store release skipped: {type(e).__name__}: {e}")
        return [], [], {}
    # Ruling 83: a line the person answered "someone else" about for one of its conversations (for the page the name now means), or
    # one holding words of a conversation filed to another page, is not released onto it whole: the line stays as it is.
    from api.services import which_one_file

    try:
        lines = {line.name.lower(): line for line in pending_store.load(memory_path)}
        releases = [rel for rel in releases if not which_one_file.blocked(lines.get(rel.name.lower()), rel.target)]
    except Exception as e:  # noqa: BLE001 - a store that cannot be read releases nothing this cycle
        logger.warning(f"pending-store release skipped: {type(e).__name__}: {e}")
        return [], [], {}
    offered: list[Claim] = []
    credit: dict[str, list[str]] = {}
    for rel in releases:
        for claim in rel.claims:
            # A claim held as this name's object belongs to its subject's page (`pending_store.ready`).
            on_page = {c.id for c in existing_by_subject.get(claim.subject, [])}
            episodes = credit.setdefault(claim.subject, [])
            for ep in claim.source_episodes:
                if ep and ep not in episodes:
                    episodes.append(ep)
            if claim.id not in on_page:
                offered.append(claim)
    return releases, offered, credit


HELD_PREFIX = "held:"


def _split_held(claims: list[Claim]) -> tuple[list[Claim], dict[str, list[Claim]]]:
    """The claims touching a held name (``held:<slug>`` from :func:`subject_resolver`), taken out of the page path and
    keyed by the held name's plain slug — the pending line's (``pending_store.hold``) — with the marker removed."""
    kept: list[Claim] = []
    held: dict[str, list[Claim]] = {}
    for claim in claims:
        subject, obj = str(claim.subject or ""), str(claim.object or "")
        if subject.startswith(HELD_PREFIX):
            claim.subject = subject[len(HELD_PREFIX):]
            if obj.startswith(HELD_PREFIX):
                claim.object = obj[len(HELD_PREFIX):]
            held.setdefault(claim.subject, []).append(claim)
        elif obj.startswith(HELD_PREFIX):
            claim.object = obj[len(HELD_PREFIX):]
            held.setdefault(claim.object, []).append(claim)
        else:
            kept.append(claim)
    return kept, held


def _credit_episodes(frontmatter: dict, episodes: list[str] | None) -> bool:
    """R-HP8: the conversation a released claim was heard in credits the page —
    G48's transitive credit through ``source_episodes`` — in the same write.
    True when the frontmatter changed."""
    if not episodes:
        return False
    raw = frontmatter.get("source_episodes")
    have = [str(e) for e in raw] if isinstance(raw, list) else ([str(raw)] if raw else [])
    missing = [e for e in episodes if e and e not in have]
    if not missing:
        return False
    frontmatter["source_episodes"] = have + missing
    return True


def land_answered(memory_path: Path, release: Release, settings, *,
                  now_date: str | None = None) -> tuple[list[str], list[str]]:
    """G209 held release (2026-10-27): put an answered line's claims onto their pages — the person's inbox answer said
    the held name IS ``release.target`` (`pending_store.answered`). Each claim goes to its subject's page (the target,
    or for a claim held as the name's object, the other page that holds it) through Stage 3 exactly as Stage 5.56's
    release sends them (R-HP6): the released claims as incoming against the page's own claims
    (``reconcile_stage3``, decay left to Sleep), so a restated claim is reinforced, not written twice, and a
    single-valued one supersedes or asks as it would have in a cycle. The reconciler's questions go to the inbox and
    its audit to the ledger, as the cycle's do; the conversation each claim was heard in credits its page (R-HP8). A
    claim whose page is missing, or whose page's fence cannot be read, stays held.

    Returns ``(memory-relative paths written — pages and new or changed inbox questions, ids now on a page)``; the
    caller drops exactly those ids from the line (`pending_store.drop_released`) and commits the paths."""
    memory_path = Path(memory_path)
    entities_dir = memory_path / "entities"
    files: dict[str, Path] = {}
    parsed_by: dict[str, object] = {}
    existing_by_subject: dict[str, list[Claim]] = {}
    by_subject: dict[str, list[Claim]] = {}
    for claim in release.claims:
        by_subject.setdefault(str(claim.subject or ""), []).append(claim)
    for subject in by_subject:
        filepath = bank_file(entities_dir, subject) if subject else None
        if filepath is None or not filepath.is_file():
            continue
        try:
            parsed = markdown_parser.parse(filepath)
            existing_by_subject[subject] = parse_claims(parsed.body, strict=True)
        except Exception as e:  # noqa: BLE001 - an unreadable fence keeps its claims held, never overwritten
            logger.warning(f"answered release skipped a page: {type(e).__name__}")
            continue
        files[subject], parsed_by[subject] = filepath, parsed
    if not existing_by_subject:
        return [], []
    as_read = {subject: [c.to_dict() for c in claims] for subject, claims in existing_by_subject.items()}
    incoming: list[Claim] = []
    for subject, claims in by_subject.items():
        if subject in existing_by_subject:
            have = {c.id for c in existing_by_subject[subject]}
            incoming.extend(c for c in claims if c.id not in have)
    reconciled, nudges, audit = reconcile_stage3(incoming, existing_by_subject, settings, now_date=now_date,
                                                 decay=False)
    for entry in audit:
        try:
            telemetry.record_audit([entry], subject_hint=release.target, bank=memory_path.name, stage="reconcile")
        except Exception:  # noqa: BLE001 - the ledger is never worth the answer
            pass
    written: list[str] = []
    for subject, filepath in files.items():
        parsed = parsed_by[subject]
        claims = reconciled.get(subject, existing_by_subject[subject])
        episodes: list[str] = []
        for claim in by_subject[subject]:
            for ep in claim.source_episodes:
                if ep and ep not in episodes:
                    episodes.append(ep)
        credited = _credit_episodes(parsed.frontmatter, episodes)
        changed = [c.to_dict() for c in claims] != as_read[subject]
        if not (changed or credited):
            continue
        body = write_claims(parsed.body, claims) if changed else parsed.body
        if changed:
            body = _retire_replaced(parsed.frontmatter, body, existing_by_subject[subject], claims)
            try:
                from api.services import conflict_resolver

                body = conflict_resolver.refresh_related(subject, parsed.frontmatter, body, memory_path,
                                                         conflict_resolver._edges_by_entity(memory_path), claims)
            except Exception as e:  # noqa: BLE001 - a derived view never costs the claims
                logger.warning(f"Related refresh skipped for a page: {type(e).__name__}")
        markdown_parser.write(filepath, parsed.frontmatter, body)
        written.append(f"entities/{filepath.name}")
    if nudges:
        from api.services.inbox_generator import write_claim_nudges

        inbox = memory_path / "inbox"
        before = {p.name: p.read_bytes() for p in inbox.glob("inbox-*.md")} if inbox.is_dir() else {}
        write_claim_nudges(nudges, memory_path)
        after = {p.name: p.read_bytes() for p in inbox.glob("inbox-*.md")} if inbox.is_dir() else {}
        written.extend(f"inbox/{name}" for name, data in sorted(after.items()) if before.get(name) != data)
    landed = [c.id for subject in files for c in by_subject[subject]]
    return written, landed


def _settle_store(
    memory_path: Path, releases: list[Release], written: set[str],
    offers: dict[str, list[Claim]], stage1_ids: set[str], reserved: frozenset[str] = frozenset(),
) -> dict:
    """G141 PJ-0b, after the write: release the lines whose page took their claims
    (R-HP4), then hold what is still page-less (R-HP2) — release first, so no
    line is handed new claims in the pass that retires it. Each store call is
    guarded (R-HP10): a failure is logged and costs only the hold — what could
    not be held is counted page-less by the caller. Returns R-HP12's counts."""
    counts = {"claims_held": 0, "claims_hold_capped": 0, "claims_released": 0, "claims_waiting": 0,
              "saves_held_capped": 0, "hold_failed": False}
    done = [rel for rel in releases if all(c.subject in written for c in rel.claims)]
    try:
        pending_store.release(memory_path, [rel.name for rel in done])
        counts["claims_released"] = sum(len(rel.claims) for rel in done)
    except Exception as e:  # noqa: BLE001 - the lines stay and release next cycle
        logger.warning(f"pending-store release not recorded: {type(e).__name__}: {e}")
    if len(done) < len(releases):
        logger.info(
            f"Claim pipeline: {len(releases) - len(done)} pending name(s) keep their held claims "
            f"until their page can be written"
        )
    try:
        outcomes = hold_page_less(
            {s: [c for c in claims if c.id in stage1_ids] for s, claims in offers.items()}, memory_path,
            # Only when a non-person name is spelled like a self-reference: the common call keeps its shape.
            **({"reserved": reserved} if reserved else {}))
        counts["claims_held"] = sum(o.held for o in outcomes.values())
        counts["claims_hold_capped"] = sum(o.capped for o in outcomes.values())
        # G245: of those, the claims a line only saves named was refused past its three (`saves_bounded.MAX_HELD_CLAIMS`).
        counts["saves_held_capped"] = pending_store.saves_refused(
            memory_path, {s: o.capped for s, o in outcomes.items() if o.capped})
    except Exception as e:  # noqa: BLE001 - unheld claims are counted page-less, and owed by the caller (G286)
        counts["hold_failed"] = True
        logger.warning(f"page-less claims not held: {type(e).__name__}: {e}")
    try:
        counts["claims_waiting"] = pending_store.waiting(memory_path)[0]
    except Exception:  # noqa: BLE001 - a count is never worth a failure
        pass
    return counts


def _ask_shared_numbers(memory_path: Path, reconciled: dict[str, list[Claim]], incoming: list[Claim],
                        owner_id: str | None) -> None:
    """One "is <a> the same as <b>?" per pair of person pages holding one current number (`phone_numbers.shared_pairs`)
    — the record raising it, as `role_people` does (no conversation names both, and a household shares a line). The
    answer is the person's: nothing is merged here. Never costs the cycle."""
    touched = {c.object for c in incoming if phone_numbers.is_number_claim(c)}
    if not touched:
        return
    try:
        from api.services.clarification_manager import ClarificationManager

        entities_dir = memory_path / "entities"
        for a, b in phone_numbers.shared_pairs(reconciled, touched, owner_id=owner_id):
            paths = bank_file(entities_dir, a), bank_file(entities_dir, b)
            if not all(p is not None and p.is_file() for p in paths):
                continue
            names = [str(markdown_parser.parse(p).frontmatter.get("name") or "") for p in paths]
            item = ClarificationManager(memory_path).create(
                entity_name=names[0] or a, source_episode="", uncertainty_type=f"Possible duplicate of {names[1] or b}",
                suggested_classification="person", suggested_confidence=0.6,
                source_context=f"You gave the same number for {names[0] or a} and {names[1] or b}.")
            if not item:
                continue
            item_path = memory_path / "inbox" / f"{item}.md"
            parsed = markdown_parser.parse(item_path)
            parsed.frontmatter["entity_id"] = a
            parsed.frontmatter["merge_target_hint"] = b
            markdown_parser.write(item_path, parsed.frontmatter, parsed.body)
    except Exception as e:  # noqa: BLE001 - a question is never worth the claims
        logger.warning(f"Shared-number question skipped: {type(e).__name__}")


_HELD_FIELDS = ("decayed_through", "confidence")


def _only_held(a: dict, b: dict, lines: tuple[float, ...] | None = None, shared: frozenset = frozenset()) -> bool:
    """``a`` differs from the line ``b`` (both ``Claim.to_dict`` rows) in nothing but ``decayed_through`` and a confidence
    the line may keep (``claim_watermarks.holdable``). A claim id on more than one line (``shared``) is never held:
    `claim_watermarks` keeps one entry per id, which cannot carry two lines' values."""
    if a == b:
        return True
    if a.get("id") in shared:
        return False
    if a.get("confidence") != b.get("confidence") and not claim_watermarks.holdable(b.get("confidence"),
                                                                                    a.get("confidence"), lines):
        return False
    return {k: v for k, v in a.items() if k not in _HELD_FIELDS} == {k: v for k, v in b.items() if k not in _HELD_FIELDS}


def _only_watermarks(now: list[dict], on_page: list[dict] | None, lines: tuple[float, ...] | None = None,
                     shared: frozenset = frozenset()) -> bool:
    """True when ``now`` differs from the page's claims (``on_page``, both as ``Claim.to_dict`` rows) in nothing but
    what ``claim_watermarks`` holds (:func:`_only_held`): the same claims, in the same order, every other field equal."""
    if on_page is None or len(now) != len(on_page):
        return False
    return all(_only_held(a, b, lines, shared) for a, b in zip(now, on_page))


def _shared_ids(*by_subject: dict) -> frozenset:
    """Claim ids on more than one line, in any of the ``{subject: [Claim]}`` maps."""
    shared: set = set()
    for claims_by in by_subject:
        seen: set = set()
        for claims in (claims_by or {}).values():
            for c in claims or ():
                (shared if c.id in seen else seen).add(c.id)
    return frozenset(shared)


def _hold_watermarks(claims: list[Claim], on_page: list[Claim], watermarks: "claim_watermarks.Pending",
                     crossing: tuple[float, ...] | None = None, shared: frozenset = frozenset()) -> list[Claim]:
    """The claims to write onto a page that is written anyway: a claim that differs from its line on the page
    (``on_page``, as parsed now) in nothing but ``decayed_through`` (and a confidence the line may keep,
    ``claim_watermarks.holdable``) is written as the page holds it, a copy with the page's date and confidence,
    and the newer ones go to ``claim_watermarks`` (G171, 2026-12-07/08). A real change to one fact on the owner's page
    rewrote all ~8,900 of its ledger lines the night's decay had moved only the date of."""
    lines = {c.id: c for c in on_page}
    out: list[Claim] = []
    for c in claims:
        line = lines.get(c.id)
        if line is not None and c.id not in shared and (c.decayed_through != line.decayed_through
                                                        or c.confidence != line.confidence):
            held = copy.copy(c)
            held.decayed_through = line.decayed_through
            if claim_watermarks.holdable(line.confidence, c.confidence, crossing):
                held.confidence = line.confidence
            row = line.to_dict()
            if held.to_dict() == row:
                watermarks.moved([c], {c.id: row})
                out.append(held)
                continue
        out.append(c)
    return out


def _load_existing_claims_by_subject(memory_path: Path, *, versions: dict | None = None,
                                     loaded: dict | None = None) -> dict[str, list[Claim]]:
    """Parse every entity page's ```claims block into ``{subject_id: [Claim]}``.

    Keyed by the page stem (the subject id), which is what Stage 1 emission and
    the reconciler use as ``claim.subject``. Pages with no block contribute an
    empty list so the reconciler still keys correctly. Each page is parsed once
    per version of it, across batches (`claim_reads`); every caller gets its own
    claims, as a fresh parse gave them; ``versions`` gets each page's version as
    read (`claim_reads.unchanged`).

    Each claim carries its watermark as `claim_watermarks` keeps it (a date a decay pass moved without writing the
    page); ``loaded`` gets the version of each page that changed by it, as handed out.
    """
    by_subject = claim_reads.bank_claims(memory_path, versions=versions)
    entries = claim_watermarks.load(memory_path)
    if entries:
        for subject, claims in by_subject.items():
            if claim_watermarks.apply(memory_path, claims, entries=entries) and loaded is not None:
                loaded[subject] = claim_reads.version_of(claims)
    return by_subject


class _ClaimsOnDemand:
    """``{subject_id: [Claim]}`` read page by page on first ask — the same parse as
    :func:`_load_existing_claims_by_subject` for the one page asked about. For a reader that looks up a few subjects
    (Stage 5.56's question refresh) instead of every page in the bank (F7, benchmarks/scale)."""

    def __init__(self, memory_path: Path):
        self._dir = Path(memory_path) / "entities"
        self._read: dict[str, list[Claim]] = {}

    def get(self, subject, default=None):
        subject = str(subject or "")
        if subject not in self._read:
            path = self._dir / f"{subject}.md"
            if not subject or "/" in subject or "\\" in subject or subject.startswith(".") or not path.is_file():
                return default
            claims = claim_reads.page_claims(path)
            if claims is None:
                return default
            self._read[subject] = claims
        return self._read[subject]


def claims_on_demand(memory_path: Path) -> _ClaimsOnDemand:
    return _ClaimsOnDemand(memory_path)


def _relabel_event_labels(claims: list[Claim]) -> tuple[list[Claim], int]:
    """R-PJB12: a Stage-1 relationship labelled like an event predicate becomes
    `relates-to` — only progress.py writes events (G141 §5.1), and a projected
    relationship has no status and no born-closed validity. `predicate_raw` is
    dropped so Stage 3 raises no normalization-audit card: this is a code rail,
    not a vocabulary fold the person could confirm or undo. Counted, no text."""
    n = 0
    for c in claims:
        if is_event(c):
            c.predicate = "relates-to"
            if hasattr(c, "predicate_raw"):
                delattr(c, "predicate_raw")
            n += 1
    if n:
        logger.info(f"Claim pipeline: {n} event-labelled relationship(s) relabelled relates-to")
    return claims, n


def _kinds(existing_entities: list[dict] | None, extracted: list[dict]) -> dict[str, str]:
    """``{page id: entity type}``: the pages' own, then what this extraction calls a name it brings."""
    out = {sanitize_id(str(e.get("name") or "")): str(e.get("type") or "")
           for ex in extracted for e in ex.get("entities") or [] if isinstance(e, dict)}
    out.update({str(e.get("id") or ""): str(e.get("type") or "") for e in existing_entities or []})
    return out


def run_claim_pipeline(
    extracted: list[dict],
    existing_entities: list[dict],
    memory_path: Path,
    settings,
    *,
    now_date: str | None = None,
    extra_claims: list[Claim] | None = None,
    name_to_id: dict[str, str] | None = None,
    decay: bool = True,
    decided_names: list[str] | None = None,
    revisions: dict | None = None,
    value_judge: Callable[[str], dict] | None = None,
    value_reread: Callable[[str], dict] | None = None,
    revision_verdicts: list | None = None,
    revision_support: dict | None = None,
    skip_written: bool = False,
) -> dict:
    """Emit → release → reconcile → write → hold claims over the live entity pages (additive).

    Args:
        extracted: Stage-1 extraction output (per-episode entities/relationships,
            origin-stamped). Projected into agent-extracted claims.
        existing_entities: Stage 2's ``existing`` list — read for the
            ``owner: true`` page "the user" maps onto (G141 PJ-0). Write-back
            still re-reads pages from disk, to see the entity path's fresh writes.
        memory_path: active memory bank dir.
        settings: carries ``litellm_model`` / thresholds / ``memory_path``.
        now_date: reconciliation/decay reference date (ISO); defaults to today.
        extra_claims: pre-built claims to inject alongside the projected ones —
            the manual-edit / clarification (``user_stated`` + human-origin) path.
            Never held (R-HP2).
        name_to_id: Stage 2's ``resolve(...)["name_to_id"]`` — every endpoint is
            keyed through it (R-CS1), and a held name is released onto Stage 2's
            exact verdict for it (R-HP5). ``None`` keeps ``sanitize_id``.
        decay: ``False`` skips claim decay (a drain charges it once, in its last
            batch — ``sleep_drain``); everything else runs.
        decided_names: Stage 2's ``resolve(...)["decided_names"]`` — the names it joined or created this cycle; a line
            held against a page that bears its name is released there only on these (G209).
        revisions: ``{episode id: episode_revision.Revision}`` — conversations read before and edited since (G104):
            their spans move onto the new body, and what only the removed text said is closed (`episode_revision`).
        value_judge: Sleep's small judge as ``prompt -> dict`` (`value_alignment.judge_for`); ``None`` makes no call.
            A new value whose attribute no value on its page is worded like is shown to it once per page, so a value
            said again in other words (another language included) replaces the old one (G148, 2026-11-23).
        value_reread: the cycle's main model as ``prompt -> dict`` (`value_alignment.judge_for(main=True)`): a page whose
            new value the small judge left alone is read once more by it (2026-11-24); ``None`` makes no second call.
        revision_verdicts: ``revision_pairs.Verdict`` list — pairs of an edited conversation's old claim and its re-read's
            claim of the same two things under another predicate that both readings called the same relationship (read
            before the write window, `revision_pairs.read`); applied after Stage 3 (`revision_pairs.apply`, G104).
        revision_support: ``{claim id: revision_support.Found}`` — where a reading located the words of a claim an edited
            conversation would withdraw or could not place (another conversation, or the version read; read before the
            write window, `revision_support.read`); given to the claims before the re-anchor (G104, 2026-12-06).
        skip_written: this extraction may be partly on the pages already (`facts_owed`, G286): a claim whose id a page
            holds, open or closed, is not placed again.

    Returns a dict: ``{"nudges": [...], "audit": [...], "claims_written": int,
    "subjects_written": int, "subjects_skipped": int, "claims_page_less": int,
    "page_less_subjects": [ids], "relabelled_events": int, "claims_held": int,
    "claims_hold_capped": int, "claims_released": int, "claims_waiting": int,
    "saves_folded": int, "saves_closed": int, "saves_held_capped": int,
    "pages_failed": int, "hold_failed": bool (G286: claims the caller must not count as written),
    "revision_closed": {page id: [the revised episodes that closed a claim on it]}}`` (G104).
    ``claims_page_less`` counts claims neither written nor held (G141 PJ-0b);
    ``page_less_subjects`` stays in memory only (R-CS3: a subject id is a slug
    of a name, so it is never logged); the four hold counts are R-HP12's;
    ``relabelled_events`` is R-PJB12's. Never raises on a missing subject page
    or a pending-store failure — the promotion model owns page creation, and a
    store failure costs the hold, never the cycle's claims (R-HP10).
    """
    today = now_date or str(date.today())
    memory_path = Path(memory_path)

    # ---- Stage 1: emit claims from extraction ----
    # G169: Stage 2's qualified self-reference decision, rebuilt from its own inputs.
    # G104 shape 1: a re-read relationship from unchanged words is a candidate only, written only where both readings
    # agreed it replaces the first read's claim of those words (`revision_pairs.keep_paired`; idempotent).
    revision_pairs.keep_paired(extracted)
    refs = owner_identity.self_references(existing_entities, extracted, memory_path, settings)
    owner_id = refs.owner_id
    incoming: list[Claim] = entities_to_claims(
        extracted, memory_path, resolve_id=subject_resolver(name_to_id, owner_id, refs))
    # Ruling 80 (G246): what Sleep wrote from saves that hold none of his words is the author's, however it was drawn.
    saves_bounded.attribute_to_authors(incoming, saves_bounded.for_bank(memory_path))
    incoming, relabelled = _relabel_event_labels(incoming)
    # Stage-1 only — never the person's extra_claims, never a released claim:
    # the only claims a hold ever takes (R-HP2).
    stage1_ids = {c.id for c in incoming}
    # G209 (2026-10-27): a claim whose subject OR object is a name Stage 2 held although a page bears it never reaches a
    # page: it is held on that name's pending line under the plain slug (as its subject, or as another page's claim
    # with it as the object), never written with a ``held:`` value, never keyed to the page sharing its name.
    incoming, held_offers = _split_held(incoming)

    # ---- G141 PJ-0b: release what was held for a name that has a page now ----
    # Released claims go FIRST, so they meet Stage 3 as the page's own claims
    # would have had it existed when they were heard (R-HP6): a newer
    # single-valued claim supersedes them, where the other order would ask.
    held_withdrawn: list[str] = []
    if revisions:
        # G104: what a name without a page holds from an edited conversation follows its words onto the new body
        # before any of it is released onto a page (spans only; `pending_store.reanchor_held`).
        try:
            held_gone: list[str] = []
            offered = [c for offers in held_offers.values() for c in offers] + list(incoming)

            def _move_held(held: list[Claim]) -> int:
                # G104 (2026-12-06): the words a reading located for a claim first (`revision_support.apply`).
                supported = revision_support_mod.apply(held, revision_support or {})
                # 2026-12-08: a span minted on a version Sleep never marked read is placed from that version.
                episode_revision.place_older(memory_path, held, revisions)
                held_plan = episode_revision.reanchor({"": held}, revisions)
                # G104 slice 3 (T3): a held claim only the removed text said is withdrawn BEFORE its release — it never
                # reaches a page carrying a value the conversation no longer states, and the revision's own value
                # (read this batch) is the one that lands. Held claims are never human, an event or another
                # conversation's (`episode_revision._closable`, `reanchor`), so nothing independent is dropped.
                held_gone.extend(held_plan.revised_out)
                # A held claim the revision dates differently (the date is on another line than its span) is replaced
                # by the revision's own, held or on a page: it must not be released carrying the old date.
                held_gone.extend(episode_revision.redated(held, offered, revisions))
                return held_plan.reanchored + supported

            held_moved = pending_store.reanchor_held(memory_path, _move_held)
            if held_gone:
                held_withdrawn = sorted(set(held_gone))
                pending_store.drop_held(memory_path, held_withdrawn)
            if held_moved:
                logger.info(f"Claim pipeline: {held_moved} held span(s) re-anchored onto revised conversations")
            if held_withdrawn:
                logger.info(f"Claim pipeline: {len(held_withdrawn)} held claim(s) the removed text alone said dropped")
        except Exception as e:  # noqa: BLE001 - a store failure costs the move, never the cycle (R-HP10)
            logger.warning(f"Held spans not re-anchored: {type(e).__name__}")
    # What each page holds now, as read: the reconciler edits claims in place (decay, supersede), so the write-back
    # compares against this to render only the pages that changed (F6, benchmarks/scale). A page whose claims still
    # pickle to the bytes they were read from is skipped without a compare (`claim_reads.unchanged`, 2026-12-07).
    read_versions: dict[str, bytes | None] = {}
    loaded_versions: dict[str, bytes | None] = {}   # a page as handed out, when `claim_watermarks` moved a date on it
    existing_by_subject = _load_existing_claims_by_subject(memory_path, versions=read_versions, loaded=loaded_versions)
    if skip_written:
        on_pages = {c.id for claims in existing_by_subject.values() for c in claims}
        incoming = [c for c in incoming if c.id not in on_pages]
    releases, released, credit = _releases(memory_path, name_to_id, existing_by_subject, decided_names)
    # G104 (2026-11-25): which line each claim released now left and the page it went to, by the claim object Stage 3 is
    # handed — a verdict made on a held claim is applied to that claim alone (`revision_pairs.apply`).
    offered_now = {id(c) for c in released}
    moved = {c.id: revision_pairs.Moved(c, rel.name, sanitize_id(rel.name), rel.target)
             for rel in releases for c in rel.claims if id(c) in offered_now}
    incoming = released + incoming
    # G61 S1 reads this as "newly written by this pass" — true of a released claim too (R-HP8).
    emitted_ids = stage1_ids | {c.id for c in released}
    if extra_claims:
        incoming = incoming + list(extra_claims)
    # Ruling 55: what the person's line says of each number, and whether its page may take it (held ones too).
    incoming, number_audit = phone_numbers.annotate(incoming, memory_path, owner_id)

    # G148 (2026-11-23): a value that names another page's thing, and matches a value open there, is that page's.
    routed = [{"action": "value_routed", "claim": claim_id, "from": was, "to": now}
              for claim_id, was, now in route_values_to_their_thing(incoming, existing_by_subject)]

    # G148 (2026-11-23): a value worded unlike every value on its page is shown to the judge, one call a page, and takes
    # the predicate of the one it restates; Stage 3 then closes the older as it does for any same-attribute value.
    routed.extend(value_alignment.align(incoming, existing_by_subject, value_judge, memory_path,
                                         reread=value_reread))

    # G148 (2026-11-23): a value that names what a conversation dropped ("Python with Pillow", after "dropped Python"),
    # asked once beside that ending's own words; Stage 3 closes the ones the judge says it made out of date.
    ended_values, ended_audit = value_ended.plan(incoming, existing_by_subject, value_judge, memory_path)
    routed.extend(ended_audit)

    # G289 (2026-12-21): a line whose words say something changed ("it keeps its data in X now") is shown the older lines
    # it could have ended; only yes answers close one, Stage 3 under its own guards (`replaced_relations`).
    replaced = replaced_relations.plan(incoming, existing_by_subject, value_judge, memory_path,
                                       _kinds(existing_entities, extracted),
                                       held=lambda: replaced_relations.held_claims(memory_path))

    # ---- G104: an edited conversation's spans re-anchored, what only its removed text said marked ----
    # G104 (2026-12-06): a claim the edit would withdraw, or could not place, first gets the words a reading located for it
    # in another conversation (it then rests on more than the edited one) or on the version read (`revision_support`).
    supported = revision_support_mod.apply(
        [c for claims in existing_by_subject.values() for c in claims] + released, revision_support or {})
    if supported:
        logger.info(f"Claim pipeline: {supported} claim(s) of edited conversations given located words")
    # 2026-12-08: spans minted on a version other than the one Sleep read (a session that grew while it was read is
    # committed unread) are placed from the version git holds under their hash, by the same rule.
    episode_revision.place_older(
        memory_path, [c for claims in existing_by_subject.values() for c in claims] + released, revisions or {})
    revision_plan = episode_revision.reanchor(existing_by_subject, revisions or {})
    # A date the revision's changed lines moved, on a claim whose span they did not touch (page claims and the ones just
    # released from the hold, against the revision's own new claims; `episode_revision.redated`).
    redated = episode_revision.redated(
        [c for claims in existing_by_subject.values() for c in claims] + released,
        [c for c in incoming if c.id in stage1_ids], revisions or {})

    revising = {ep: rev for ep, rev in (revisions or {}).items() if rev.closes and rev.changed and not rev.book}

    # ---- Stage 3: reconcile against existing in-page claims (trust-gated) ----
    reconciled, nudges, audit = reconcile_stage3(
        incoming,
        existing_by_subject,
        settings,
        now_date=today,
        **({} if decay else {"decay": False}),
        **({"ended_values": ended_values} if ended_values else {}),
        **({"replaced": replaced} if replaced else {}),
        **({"revised": revision_plan.revised_out} if revision_plan.revised_out else {}),
        **({"redated": redated} if redated else {}),
        # G104 (2026-11-25): the revisions read now that may close — a claim closed only by this conversation's own
        # correction, which its re-read states again, is current again (`claim_reconciler._edited_back`).
        **({"revising": revising} if revising else {}),
    )
    # A restatement born under an id of its own is as new to this pass as the id Stage 1 gave it.
    emitted_ids |= {c.id for c in incoming if getattr(c, "_edited_back", None)}
    audit.extend(number_audit)
    audit.extend(routed)
    # G245 (ruling 80, Track 2c): what a save's words were kept to, counted so it is never silent (`saves_bounded`).
    saves_folded = sum(1 for a in audit if a.get("action") == "save_folded")
    saves_closed = sum(1 for a in audit if a.get("action") == "save_capped")
    if saves_folded or saves_closed:
        logger.info(f"Claim pipeline: {saves_folded} save-derived claim(s) folded into one another author already said, "
                    f"{saves_closed} older one(s) closed past the {saves_bounded.MAX_OPEN_CLAIMS} a page keeps")
    withdrawn = episode_revision.settle(reconciled, revision_plan, revisions or {}, today, audit)
    # G104 (2026-11-25): the revision's re-read claim of the same relationship, worded under another predicate, takes the
    # old claim's place — only on two readings' "the same", checked again here, after Stage 3 merged the batch.
    paired = revision_pairs.apply(reconciled, list(revision_verdicts or []), revisions or {}, audit, released=moved)
    if revisions:
        superseded = sum(1 for a in audit if a.get("action") == "revised")
        logger.info(f"Claim pipeline: {len(revisions)} revised conversation(s): {revision_plan.reanchored} span(s) "
                    f"re-anchored, {revision_plan.stale} no longer in the text, {superseded} claim(s) replaced by "
                    f"the revision, {withdrawn} withdrawn")
    # G113 — every supersede/reject the reconciler decided lands in the ledger.
    # One pass covers every subject, so the subject is recovered per entry from
    # the claim ids involved rather than passed once for the whole batch.
    subject_by_id = {c.id: c.subject for claims in existing_by_subject.values() for c in claims}
    subject_by_id.update({c.id: c.subject for c in incoming})
    for entry in audit:
        subject = subject_by_id.get(entry.get("by") or entry.get("dropped")) or subject_by_id.get(
            entry.get("closed") or entry.get("kept")
        )
        telemetry.record_audit([entry], subject_hint=subject, bank=memory_path.name, stage="reconcile")
    # G104 slice 2: the pages where a revision closed a claim — their prose follows (`revision_prose`, Stage 5.58).
    revision_closed: dict[str, list[str]] = {}
    for entry in audit:
        if entry.get("action") in ("revised", "revision_withdrew"):
            closed_id = entry.get("closed")
            ep = revision_plan.revised_out.get(closed_id) or redated.get(closed_id) or paired.get(closed_id)
            subject = subject_by_id.get(closed_id)
            if ep and subject and ep not in revision_closed.setdefault(subject, []):
                revision_closed[subject].append(ep)

    # ---- Stage 5: write reconciled claims back INTO each entity page ----
    entities_dir = memory_path / "entities"
    claims_written = 0
    subjects_written = 0
    pages_changed = 0   # files this pass actually wrote; `subjects_written` also counts pages left as they were
    subjects_skipped = 0
    pages_failed = 0
    written_subjects: list[str] = []
    page_less_subjects: list[str] = []
    page_less_claim_ids: list[str] = []
    page_less_offers: dict[str, list[Claim]] = {}
    edges_by_entity: dict | None = None
    watermarks = claim_watermarks.Pending(memory_path)
    held_lines = decay_held.lines(settings)   # the lines a held confidence never crosses (`decay_held.LINES`)
    # A claim id on two lines (a page and its twin both carry it; measured: 21 of the owner's ~27,000) is written, never
    # held: one `claim_watermarks` entry per id cannot carry two lines' values (2026-12-08).
    shared = _shared_ids(existing_by_subject, reconciled)
    related_reads: dict = {}   # each linked page read once per version of it, this pass (`refresh_related`'s memo)

    def _fresh_related(subject: str, frontmatter: dict, body: str, claims: list[Claim]) -> str:
        nonlocal edges_by_entity
        from api.services import conflict_resolver

        try:
            if edges_by_entity is None:   # one read of graph_edges.yaml per pass, only when a page changed
                edges_by_entity = conflict_resolver._edges_by_entity(memory_path)
            return conflict_resolver.refresh_related(subject, frontmatter, body, memory_path, edges_by_entity, claims,
                                                     reads=related_reads)
        except Exception as e:  # noqa: BLE001 - a derived view never costs the claims
            logger.warning(f"Related refresh skipped for a page: {type(e).__name__}")
            return body

    for subject, claims in reconciled.items():
        if not claims:
            continue
        filepath = entities_dir / f"{subject}.md"
        if not filepath.exists():
            # G141 PJ-0: not written — the promotion model owns page creation —
            # and never extracted again: this cycle marks the episode processed
            # (`sleep_cycle._mark_episodes_processed`). PJ-0b holds them with the
            # subject's pending entity after this loop; what it cannot hold is counted.
            subjects_skipped += 1
            page_less_subjects.append(subject)
            page_less_claim_ids.extend(c.id for c in claims)
            page_less_offers[subject] = claims
            continue
        version = read_versions.get(subject)
        loaded = loaded_versions.get(subject, version)
        rows = None
        if not credit.get(subject) and (claim_reads.unchanged(claims, loaded)
                                        or (rows := [c.to_dict() for c in claims]) == claim_reads.as_read(loaded)):
            # Nothing to write: the claims are as this pass was handed them. Counted as before.
            watermarks.keep(claims, lambda: claim_reads.as_read(version))
            subjects_written += 1
            written_subjects.append(subject)
            claims_written += len(claims)
            continue
        if not credit.get(subject) and version is not None:
            on_page = claim_reads.as_read(version)
            if _only_watermarks(rows if rows is not None else [c.to_dict() for c in claims], on_page, held_lines,
                                shared):
                # Only decay watermarks moved (a fact already at 0 charged another day): nothing a reader sees changed,
                # so the page is not written or re-related; the dates go to `claim_watermarks`. Counted as before.
                watermarks.moved(claims, {row.get("id"): row for row in on_page})
                subjects_written += 1
                written_subjects.append(subject)
                claims_written += len(claims)
                continue
        try:
            parsed = markdown_parser.parse(filepath)
            # strict guard: if the existing block is unparseable, raise (caught
            # below) instead of overwriting claims we could not read.
            before = parse_claims(parsed.body, strict=True)
            new_body = write_claims(parsed.body, _hold_watermarks(claims, before, watermarks, held_lines, shared))
            if new_body != parsed.body:
                new_body = _retire_replaced(parsed.frontmatter, new_body, before, claims)
                # Related names each link by the claims as now written, not as Stage 5 read them before this pass.
                new_body = _fresh_related(subject, parsed.frontmatter, new_body, claims)
            # R-HP8: the conversation a released claim was heard in credits the page.
            credited = _credit_episodes(parsed.frontmatter, credit.get(subject))
            if new_body != parsed.body or credited:
                markdown_parser.write(filepath, parsed.frontmatter, new_body)
                pages_changed += 1
            subjects_written += 1
            written_subjects.append(subject)
            claims_written += len(claims)
        except Exception as e:  # never let a single bad page abort the cycle; the caller keeps what it owes (G286)
            pages_failed += 1
            logger.warning(
                f"claim write-back skipped for {subject}: {type(e).__name__}: {e}"
            )

    try:
        watermarks.save()
    except OSError as e:  # the dates fall back to the pages' own, older ones: charged again from there, never lost
        logger.warning(f"Claim watermarks not saved: {type(e).__name__}")

    # Ruling 55: two people holding one current number is a duplicate-people signal (G209): a question.
    _ask_shared_numbers(memory_path, reconciled, incoming, owner_id)

    for slug, claims in held_offers.items():
        page_less_offers.setdefault(slug, []).extend(claims)
        page_less_claim_ids.extend(c.id for c in claims)

    # ---- G141 PJ-0b: settle the pending store — release, then hold (R-HP4, R-HP10) ----
    hold = _settle_store(memory_path, releases, set(written_subjects), page_less_offers, stage1_ids,
                         refs.reserved_slugs())
    if any(a.get("action") == "replaced" for a in audit):
        # After the hold: a fact that waits under a name is closed there, and each close leaves its Undo.
        try:
            from api.services import engine_select

            titles = {str(e.get("id") or ""): str(e.get("name") or "") for e in existing_entities or []}
            replaced_relations.record(memory_path, audit, reconciled, replaced.held,
                                      lambda page: titles.get(page) or page.replace("-", " ").title(),
                                      by=engine_select.author_model(settings))
        except Exception as e:  # noqa: BLE001 - the closes stand on their pages, in git; only the Undo row is missing
            logger.warning(f"Replaced lines not recorded: {type(e).__name__}")
    # G104 (2026-11-25): a claim judged while held, whose line still holds it, gives way to the re-read's claim of the
    # same relationship only once that claim is held in the same line (`revision_pairs.apply_held`, after the hold).
    if revision_verdicts and revisions:
        try:
            held_audit: list[dict] = []
            held_paired = revision_pairs.apply_held(memory_path, list(revision_verdicts), revisions, held_audit,
                                                    done=paired)
            for entry in held_audit:
                telemetry.record_audit([entry], subject_hint=next(
                    (v.old_subject for v in revision_verdicts if v.old_id == (entry.get("closed") or entry.get("kept"))),
                    None), bank=memory_path.name, stage="reconcile")
            audit.extend(held_audit)
            paired = {**paired, **held_paired}
        except Exception as e:  # noqa: BLE001 - a store failure costs the replacement, never the cycle (R-HP10)
            logger.warning(f"Held revision pairs not applied: {type(e).__name__}")
    claims_page_less = sum(len(claims) for claims in page_less_offers.values()) - hold["claims_held"]

    # ---- G61 phase 2 S1 (spec §5.2, plan R-AC33): a link the cited words contain ----
    # A URL sitting verbatim inside a newly written Stage-1 claim's evidence span
    # is where that fact can be checked. Zero LLM, never a URL Stage 1 made up;
    # only on a page this pass wrote, only for a world/artifact predicate. Its
    # frontmatter write rides this stage's pages into `_finalize`'s commit, under
    # the model that extracted it — the right author for it.
    sources_attached = 0
    if written_subjects:
        try:
            from api.services import fact_sources, predicates

            locus_of = predicates.build_locus_fn(memory_path)
            for subject in written_subjects:
                for claim in reconciled.get(subject, []):
                    if claim.id in emitted_ids and claim.valid_to is None:
                        sources_attached += len(fact_sources.attach_cited_urls(memory_path, subject, claim, locus_of))
        except Exception as e:  # a source is a convenience; it never costs the cycle
            logger.warning(f"cited-link source attach skipped: {type(e).__name__}: {e}")

    logger.info(
        f"Claim pipeline: {len(incoming)} emitted, "
        f"{pages_changed} pages written, {subjects_written} reconciled ({claims_written} claims), "
        f"{claims_page_less} claim(s) on {subjects_skipped} subject(s) without a page not written, "
        f"{hold['claims_held']} held for a pending name ({hold['claims_hold_capped']} over the cap, "
        f"{hold['saves_held_capped']} of them a name only saves named), "
        f"{hold['claims_released']} released onto their page, {hold['claims_waiting']} waiting, "
        f"{sources_attached} cited links attached as sources, "
        f"{len(nudges)} claim nudges"
    )
    if page_less_claim_ids:
        # R-CS3: opaque claim ids only — never the subject, a slug of a name.
        logger.debug(f"Claim pipeline: page-less claim ids {sorted(page_less_claim_ids)}")

    return {
        "nudges": nudges,
        "audit": audit,
        "claims_written": claims_written,
        "subjects_written": subjects_written,
        "pages_changed": pages_changed,
        "pages_failed": pages_failed,
        "subjects_skipped": subjects_skipped,
        "claims_page_less": claims_page_less,
        "page_less_subjects": sorted(page_less_subjects),
        "relabelled_events": relabelled,
        # G245: save-derived claims folded into the same fact another author said, and older ones closed past a page's twelve.
        "saves_folded": saves_folded,
        "saves_closed": saves_closed,
        "revision_closed": revision_closed,
        # G104 slice 3 (T3): which claim each revision closed (`revision_cascade`) and the held claims withdrawn.
        "revised_out": dict(revision_plan.revised_out),
        "held_withdrawn": held_withdrawn,
        # G104 (2026-11-25): which claim each revision's re-read replaced under another wording (`revision_pairs`).
        "revision_paired": paired,
        **hold,
    }
