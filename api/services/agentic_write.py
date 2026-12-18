"""Agentic write path (D2/M-agentic) — an agent writes structured, observer-
tagged memory directly, reusing the existing claim layer (``claims.py`` +
``claim_reconciler.reconcile_stage3``).

This is the keystone for the "user's own agent, via MCP, writes memory" flow:
:func:`write_claim` resolves (or minimally creates) the subject entity page,
builds a single perspectival :class:`~api.services.claims.Claim`, and runs it
through the SAME deterministic, trust-gated Stage-3 reconciler the nightly
Sleep cycle uses (see ``claim_pipeline.run_claim_pipeline`` for the batch
sibling of this single-claim path). The trust invariant holds identically
here: an ``agent``/``external`` claim can never silently overwrite a claim the
user stated themselves (``observer=rodrigo`` -> ``source_trust=user_stated`` +
``origin=manual_edit``, which is the origin-gated human-protection predicate
``claim_reconciler.is_human`` recognizes) — it COEXISTs (flagged) or is
blocked and surfaces a nudge on the next Sleep cycle's inbox pass instead.

Also home to the pending-episode helpers the agent's own consolidation loop
uses: :func:`list_unprocessed_episodes` / :func:`mark_episodes_processed`, so
an agent can read what Cicada hasn't consolidated yet and check work off
without waiting for the nightly Sleep cycle.

Nothing here ever raises on a normal (even malformed) input — a bad call from
an agent degrades to an ``action: "error"`` result, never a crashed MCP tool
call.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from loguru import logger
from thefuzz import fuzz

from api.services import decay_policy, entity_body, episode_ids, git_service, markdown_parser, phone_numbers, telemetry
from api.services import private_store
from api.services import write_trace
# Aliased on purpose: `write_claim` takes a keyword argument named `evidence`
# (the MCP schema, the tests and the docs all use that name), and a bare
# `from api.services import evidence` would be shadowed inside the function.
from api.services import evidence as evidence_mod
from api.services import page_lock
from api.services.claim_reconciler import is_human, reconcile_stage3
from api.services.claims import (EVENT_PREDICATES, RETRACT_PREDICATE, Claim, MalformedClaimsBlockError,
                                 parse_claims, write_claims)
from api.services.id_utils import resolve_entity_file, sanitize_id
from api.services import sensitive_titles

_EP_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# Loose predicate -> entity-type signals for the create-page path. Deliberately
# conservative (mirrors the spirit of promote_targets._PERSON_LABEL_SIGNALS):
# under-inferring to "concept" is safe, over-inferring a wrong type is not.
_TYPE_SIGNALS: list[tuple[str, tuple[str, ...]]] = [
    ("person", (
        "reports-to", "reports to", "manager", "managed-by", "works-with",
        "works-at", "employed-by", "employed at", "interned-at", "interned at",
        "colleague", "co-worker", "knows", "met", "mentor", "supervisor",
        "advisor", "friend", "collaborat", "hired", "recruit", "interview",
        "contact", "founder", "founded", "led-by", "led by", "married-to",
        "sibling-of", "parent-of", "child-of",
    )),
    ("company", (
        "acquired-by", "acquired", "headquartered-in", "headquartered in",
        "subsidiary-of", "competitor-of",
    )),
    ("tool", (
        "uses", "built-with", "built with", "depends-on", "runs-on",
        "integrates-with", "powered-by",
    )),
    ("location", (
        "lives-in", "lives in", "located-in", "located in", "based-in",
        "based in", "born-in",
    )),
    ("deadline", ("due-by", "due by", "deadline")),
]


def _person_subject(memory_path: Path, subject: str) -> bool:
    """Whether a claim on ``subject`` lands on a person's page. With no page yet, yes: digits never wait in git on a guess."""
    page = resolve_entity_file(memory_path, subject)
    if page is None:
        return True
    return str(markdown_parser.parse(page).frontmatter.get("type") or "person") == "person"


def _infer_entity_type(predicate: str) -> str:
    """Infer a closed-set entity type from the predicate label, else 'concept'."""
    p = (predicate or "").strip().lower()
    for etype, signals in _TYPE_SIGNALS:
        if any(sig in p for sig in signals):
            return etype
    return "concept"


def _date_from_episode_id(source_episode: str | None) -> str | None:
    """Recover a YYYY-MM-DD date from an episode id/string, else None."""
    if not source_episode:
        return None
    m = _EP_DATE_RE.search(str(source_episode))
    return m.group(1) if m else None


@dataclass
class _ReconcileSettings:
    """Minimal settings shim satisfying claim_reconciler.reconcile_stage3's
    duck-typed ``settings`` argument (memory_path / litellm_model / thresholds).

    ``litellm_model`` is what ``_stamp_new`` stamps on a claim that arrives with
    no ``authored_by``: ``agent`` (F2-back R-B11), the G135 word for an agent
    that never said which it was — never a model name, since no model ran here.
    """

    memory_path: Path
    litellm_model: str = git_service.AGENT_AUTHOR
    archive_threshold: float = 0.2
    decay_nudge_threshold: float = 0.4


def _find_subject_candidates(memory_path: Path, subject: str, limit: int = 5) -> list[dict]:
    """Near-match existing entities for a subject that resolved to no exact page.

    Reconsolidation-pilot finding (2026-07-13): 4 of 5 stubs created through
    this write path were duplicates of existing, better-formed entities
    ("Raul" vs raul-perez-pelaez.md, "Tumi" vs tumi-robotics.md) because only
    exact-slug resolution runs here — Stage-2 fuzzy resolution is deliberately
    not in this path. This helper is the lightweight pre-check: stems only (no
    file parsing, cheap at personal scale), token-subset containment plus
    thefuzz token_set_ratio, same >85 bar entity_resolver uses.
    """
    entities_dir = Path(memory_path) / "entities"
    if not entities_dir.exists():
        return []
    subject_tokens = {t for t in sanitize_id(subject).split("-") if t}
    if not subject_tokens:
        return []
    subject_text = " ".join(sorted(subject_tokens))
    scored: list[dict] = []
    for filepath in entities_dir.glob("*.md"):
        stem = filepath.stem
        stem_tokens = {t for t in stem.split("-") if t}
        if not stem_tokens:
            continue
        if stem_tokens == subject_tokens:
            continue  # exact resolution already ran; only NEAR matches here
        contained = subject_tokens <= stem_tokens or stem_tokens <= subject_tokens
        score = fuzz.token_set_ratio(subject_text, " ".join(sorted(stem_tokens)))
        if contained or score > 85:
            scored.append({"entity_id": stem, "score": 100 if contained else score})
    scored.sort(key=lambda c: (-c["score"], c["entity_id"]))
    return scored[:limit]


def _ensure_subject_page(
    memory_path: Path,
    subject: str,
    predicate: str,
    source_episode: str | None,
    *,
    summary: str = "",
    attach_connection: bool = True,
) -> tuple[Path, str]:
    """Resolve the subject's entity page, creating a minimal v2 stub if absent.

    Returns ``(filepath, entity_id)``. Reuses the same create-page shape the
    Sleep cycle's conflict_resolver uses (``layout_version: 2`` +
    ``entity_body.compose_body_v2``), so an agent-created page is
    indistinguishable in structure from a Sleep-created one.

    ``summary`` is the new page's first line — ``write_claim`` passes the claim
    being written (F1 R-FX9); the old ``— created via agentic write.``
    placeholder left pages with nothing but that line and, under it, the claims
    fence. It is used only when the page is created: a later claim never
    rewrites a Summary, and Sleep's prose takes over once the subject is
    consolidated.
    """
    entities_dir = memory_path / "entities"
    entities_dir.mkdir(parents=True, exist_ok=True)

    existing = resolve_entity_file(memory_path, subject)
    if existing is not None and existing.exists():
        # resolve_entity_file can echo the CALLER's casing (not the true
        # on-disk stem) on a case-insensitive filesystem (macOS APFS) — the
        # same gotcha id_utils.resolve_entity_id documents. Recover the real
        # stem via a case-insensitive directory scan so entity_id always
        # matches the actual filename Claim.subject / K() key off of.
        real = next(
            (f for f in entities_dir.glob("*.md") if f.name.lower() == existing.name.lower()),
            existing,
        )
        return real, real.stem

    entity_id = sanitize_id(subject)
    filepath = entities_dir / f"{entity_id}.md"
    if filepath.exists():
        return filepath, entity_id

    today = str(date.today())
    display_name = subject.strip() or entity_id.replace("-", " ").title()
    entity_type = _infer_entity_type(predicate)
    frontmatter = {
        "name": display_name,
        "type": entity_type,
        "status": "active",
        "confidence": 0.5,
        "created": today,
        "last_referenced": today,
        **decay_policy.frontmatter_fields(decay_policy.default_class_for(entity_type)),
        "source_episodes": [source_episode] if source_episode else [],
        "tags": [],
        "related": [],
        "version": 1,
        "layout_version": 2,
    }
    body = entity_body.compose_body_v2(
        summary=summary or f"{display_name}.",
        key_facts=[],
        history_entries=[],
        related=[],
        links=[],
        open_questions=[],
    )
    if entity_type == "person" and attach_connection:
        # G245 (ruling 78): an agent's first claim about a new person births their page; the kept LinkedIn connection that
        # matches attaches in this same write (never a page made from a connection alone).
        try:
            from api.services import linkedin_people

            frontmatter, body = linkedin_people.Attacher(memory_path).attach(frontmatter, body, entity_id)
        except Exception as exc:  # noqa: BLE001 — the page is still born; Sleep's tail retries
            logger.warning(f"agentic write: a LinkedIn connection was not attached ({type(exc).__name__})")
    if entity_type in ("person", "company", "tool") and attach_connection:
        # Ruling 79 (b): an account the person follows attaches to a page being born, never the reason one is made.
        try:
            from api.services import follows_people

            frontmatter, body = follows_people.Attacher(memory_path).attach(frontmatter, body, entity_id)
        except Exception as exc:  # noqa: BLE001 — the page is still born; Sleep's tail retries
            logger.warning(f"agentic write: a followed account was not attached ({type(exc).__name__})")
    markdown_parser.write(filepath, frontmatter, body)
    return filepath, entity_id


def _claim_id(entity_id: str, predicate_slug: str, obj: str, observer: str) -> str:
    """A stable slug: same (subject, predicate, object, observer) => same id,
    so a re-issued identical write is idempotent through reconciliation's
    dedup/reinforce path rather than piling up duplicate claim ids."""
    digest = hashlib.sha1(
        f"{entity_id}\x00{predicate_slug}\x00{obj}\x00{observer}".encode("utf-8")
    ).hexdigest()[:8]
    return f"clm_{entity_id}_{predicate_slug}_{digest}"


def _determine_action(
    claim_id: str, reconciled_claims: list[Claim], nudges: list[dict], audit: list[dict]
) -> str:
    """Map Stage-3's outcome for THIS claim onto the tri-state contract.

    - "written": the claim (or its reinforced duplicate) is live in the page.
    - "coexist": trust protection kept a human claim intact; ours was added
      alongside it, flagged (COEXIST_FLAG / ``shadowed_by_human``).
    - "superseded": our claim did NOT make it onto the page — an existing
      claim already tops it (REJECT) or the two are tied and need a human
      call (CONFLICT_NUDGE); the existing claim stands unchanged.
    - "reinforced" (G204): the page already held this fact under another id (Sleep's, or another writer's), so our
      statement was folded into that claim as support and our own id is on the page nowhere. The caller names the
      surviving claim with :func:`_survivor`; this id must never be handed back as if it were stored.
    """
    # Open copies only: ids are deterministic per (subject, predicate, object,
    # observer), so a fact restated after G140 expiry closed it leaves the
    # closed copy on the page under the same id. Matching that one would
    # report a rejected restatement as "written" (Task 4 review round 1).
    for c in reconciled_claims:
        if c.id == claim_id and c.valid_to is None:
            if getattr(c, "_status_note", None) == "shadowed_by_human":
                return "coexist"
            return "written"
    if any(a.get("dropped") == claim_id for a in audit):
        return "superseded"
    if any(n.get("claim_id") == claim_id for n in nudges):
        return "superseded"
    # Not present anywhere and no audit/nudge trail => it was folded into an
    # existing claim as a reinforcing duplicate (same object, same key). G204: said so, never "written": the id
    # this write minted is not on the page.
    return "reinforced"


def _survivor(reconciled_claims: list[Claim], new_claim: Claim) -> Claim | None:
    """The open claim a folded write reinforced: the page's claim on the same slot and the same object, under an id
    other than the one this write minted. ``None`` when no such claim can be found (the caller then names none)."""
    from api.services.claim_reconciler import K, same_object

    return next((c for c in reconciled_claims
                 if c.id != new_claim.id and c.valid_to is None and K(c) == K(new_claim) and same_object(c, new_claim)),
                None)


def _iso_date(value) -> str | None:
    """``YYYY-MM-DD`` or ``None`` — a stated end is a date or it is nothing (G140 Q-R6)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return None


@page_lock.locked
def write_claim(
    memory_path: Path,
    subject: str,
    predicate: str,
    object: str,  # noqa: A002 - matches the domain vocabulary (subject/predicate/object)
    *,
    observer: str,
    confidence: float = 0.7,
    context: str = "general",
    source_episode: str | None = None,
    object_kind: str = "node",
    text: str | None = None,
    force_new_entity: bool = False,
    sources: list | None = None,  # strings or {ref, access} (G61 phase 2 S1, R-AC30)
    session_id: str | None = None,
    origin: str | None = None,
    evidence: list[dict] | None = None,
    authored_by: str | None = None,
    forbid_owner_observer: bool = False,
    expected_end: str | None = None,
    today: date | None = None,
    recorded_ts: str | None = None,
    attach_connection: bool = True,
) -> dict:
    """Write one atomic fact as a Claim, reusing the Sleep cycle's Stage-3
    trust-gated reconciler for dedup/supersession. Never raises.

    ``session_id`` (PR #20 review fix): the MCP session doing this write,
    stamped onto the claim itself so a direct write against an EXISTING
    entity — which never touches that entity's frontmatter
    ``source_episodes`` — still leaves a durable session-to-entity
    association for ``session_stats._group`` to read back. Distinct from
    ``source_episode``, which becomes ``Claim.source_episodes`` and (for a
    brand-new subject page only) the entity's own frontmatter list.

    ``origin`` (G71) overrides the derived G9 provenance tag. Omitted, behavior
    is byte-identical to before it existed: ``manual_edit`` for an observer
    that resolves to the owner (G117: ``owner_identity.resolve_observer`` —
    the caller may pass the portable keyword ``"owner"``, the legacy literal
    ``"rodrigo"``, or the already-resolved slug; all three normalize to one
    value before this check runs), the manual-assertion channel and the only
    one that earns ``claim_reconciler.is_human`` overwrite protection, else
    ``mcp``. A connector/webhook write passes its own tag (``"telegram"``) so
    the claim reads as user-stated without claiming manual-assertion immunity.

    ``evidence`` (G118 slice 1): ``[{"episode": <id>, "quote": <verbatim words>}]``
    — the passages that state this fact. Each quote is verified against the
    stored episode body by ``evidence.verify`` (exact → whitespace-normalised
    → case-insensitive, never fuzzy) and recorded as OFFSETS, never as the
    quote; one that cannot be located is recorded as ``reasoning`` and the
    claim is still written. Omitted, the claim carries a single ``reasoning``
    entry on ``source_episode`` (R6) — an agent's own inference, said so.

    ``authored_by`` (G135 R-R11) is the ``Cicada-Author`` of this write, set on
    the claim before reconcile so ``_stamp_new`` keeps it instead of the shim's
    ``"mcp-agentic-write"``. ``forbid_owner_observer`` (R-R23) refuses an
    observer that resolves to the owner, in any of its three spellings: a
    remote app may never record the person's own words as theirs.

    ``expected_end`` (G140 Q-R6): the date the fact says it ends, as
    YYYY-MM-DD; anything else is ignored — reported back, the claim still
    written. Stored on ``Claim.expected_end``, never as a future ``valid_to``
    (every reader takes a set ``valid_to`` to mean closed); Sleep's
    ``claim_expiry`` closes the claim after that day.

    ``today`` (G141 R-PJB7): the demo's pinned day, threaded to Stage 3's
    ``now_date`` so ``recorded_at`` is deterministic; omitted, ``recorded_at``
    reads the real clock exactly as before.

    ``recorded_ts`` (round 4 C2, R4B-5): the second an MCP write landed, passed
    by the one MCP seam (`mcp_tools`) and nothing else; stored beside
    ``session_id`` so the read path can join the claim to its captured turn.

    Returns ``{subject, entity_id, claim_id, action, observer, evidence, path,
    page_created, expected_end, expected_end_ignored}`` on success (``path`` memory-relative, so the caller can
    commit exactly the page it touched — G135 R-R11),
    or ``{subject, entity_id: None, claim_id: None, action: "error", observer,
    error}`` on any failure/bad input — the caller (MCP tool handler) can
    render either shape without a try/except of its own.

    When the subject resolves to no existing page but NEAR-matches existing
    entities, returns ``action: "ambiguous_subject"`` with ``candidates`` and
    writes nothing — ask, don't guess. Re-issue with the chosen candidate's
    entity_id as the subject, or ``force_new_entity=True`` to create a
    genuinely new page despite the near-matches.
    """
    subject_raw = (subject or "").strip()
    predicate_raw = (predicate or "").strip()
    object_raw = (object or "").strip()
    observer = (observer or "agent").strip() or "agent"
    # Ruling 55: an agent's write on a person's page holds no digits either, whatever door it came through. Only a
    # claim naming a phone there adds to the vault; its sentence never does, and any other page's digits are not this rule's.
    person_page = phone_numbers.enabled() and _person_subject(Path(memory_path), subject_raw)
    try:
        number = phone_numbers.claim_value(Path(memory_path), predicate_raw, object_raw) if person_page else None
    except phone_numbers.VaultUnavailable as exc:
        # Never the digits as a claim: the sentence says why, and nothing is written.
        return {"subject": subject_raw, "entity_id": None, "claim_id": None, "action": "error", "observer": observer,
                "error": str(exc)}
    if number is not None:
        predicate_raw, object_raw, object_kind, text = phone_numbers.PREDICATE, number, "literal", None
    elif text and person_page:
        text = phone_numbers.clean_prose(text, Path(memory_path), keep=False)   # a claim's sentence holds no number either
    from api.config import get_settings
    from api.services import owner_identity
    # `get_settings()` (not `None`) so a `CICADA_OBSERVER_OWNER` power-user
    # override reaches this, the MCP `cicada_write_claim` path — findings
    # review, G117 follow-up: passing `None` here meant rung 1 of
    # `resolve_observer`'s own documented precedence was unreachable from
    # every write_claim caller (MCP, telegram) except `inbox_service`, which
    # is the only site that already threaded a live `Settings` through.
    resolved_owner = owner_identity.resolve_observer(memory_path, get_settings())
    # G117: the caller may pass either the actual resolved value (every
    # in-process caller that already called `resolve_observer` itself, e.g.
    # `inbox_service`) or one of the two portable keywords an MCP/agent
    # caller uses without knowing the person's slug — both normalize to the
    # same stored value, so a claim's `observer` field never carries a
    # keyword, only the real owner id.
    if observer in (owner_identity.DEFAULT_OBSERVER, owner_identity.LEGACY_OBSERVER):
        observer = resolved_owner
    # G135 R-R23: outside the `if` above on purpose — a caller passing the
    # already-resolved slug (the third spelling) never enters it.
    if forbid_owner_observer and observer == resolved_owner:
        return {
            "subject": subject_raw,
            "entity_id": None,
            "claim_id": None,
            "action": "error",
            "observer": observer,
            "error": (
                "a remote app can't record a fact as the person's own words; use observer='agent' "
                "(you inferred it) or 'external' (someone else said it); nothing was written"
            ),
        }

    if not subject_raw or not predicate_raw or not object_raw:
        return {
            "subject": subject_raw,
            "entity_id": None,
            "claim_id": None,
            "action": "error",
            "observer": observer,
            "error": "subject, predicate, and object are all required.",
        }

    if (sanitize_id(predicate_raw) or "relates-to") in EVENT_PREDICATES:
        # G141 §5.1: only progress.py writes an event — without its rules a
        # plain write would store a happening with no status and no
        # born-closed validity. Checked before any page is resolved or made.
        # The reply names the tool that does write one (G141 PJ-3a), so an
        # agent's next call is the right one. R12 holds: an MCP caller that
        # holds `cicada_write_claim` holds `cicada_note_progress` (both `record`).
        return {"subject": subject_raw, "entity_id": None, "claim_id": None, "action": "error",
                "observer": observer,
                "error": f"'{sanitize_id(predicate_raw)}' is a happening or a milestone, not a plain fact; "
                         "nothing was written; record it with cicada_note_progress"}

    try:
        memory_path = Path(memory_path)

        # Resolved once: also tells the caller whether this write created the
        # page (`page_created`, for the commit line's created/updated verb).
        existing_page = resolve_entity_file(memory_path, subject_raw)
        if not force_new_entity and existing_page is None:
            candidates = _find_subject_candidates(memory_path, subject_raw)
            if candidates:
                names = ", ".join(c["entity_id"] for c in candidates)
                return {
                    "subject": subject_raw,
                    "entity_id": None,
                    "claim_id": None,
                    "action": "ambiguous_subject",
                    "observer": observer,
                    "candidates": candidates,
                    "error": (
                        f"subject '{subject_raw}' matches no page exactly but is close to: "
                        f"{names}. Re-issue with the intended entity_id as subject, or "
                        "force_new_entity=true to create a new page (nothing was written)."
                    ),
                }

        # One text for both the claim and, on a page this write creates, its
        # first Summary line (F1 R-FX9) — so the page opens with a sentence
        # about what the agent actually said, never a placeholder.
        claim_text = text or f"{subject_raw} {predicate_raw} {object_raw}"
        page, entity_id = _ensure_subject_page(
            memory_path, subject_raw, predicate_raw, source_episode,
            summary=entity_body.summary_line(claim_text, predicate=predicate_raw),
            attach_connection=attach_connection,
        )

        predicate_slug = sanitize_id(predicate_raw) or "relates-to"
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.7
        confidence = max(0.0, min(1.0, confidence))

        source_trust = "user_stated" if observer == resolved_owner else "agent_extracted"
        # Origin-gated human protection (claim_reconciler.is_human): only a
        # manual/clarification origin makes a user_stated claim overwrite-
        # protected. An explicit observer=rodrigo write through this tool IS
        # that manual-assertion channel — unless the caller names a different
        # origin (a webhook, a connector), which by construction is not.
        claim_origin = (origin or "").strip() or (
            "manual_edit" if observer == resolved_owner else "mcp"
        )

        claim_id = _claim_id(entity_id, predicate_slug, object_raw, observer)
        end = _iso_date(expected_end)
        spans = evidence_mod.verify_many(memory_path, evidence)
        if not spans:
            # R6: no citation → one `reasoning` entry on the source episode.
            # `verify` with an empty quote never locates, but it still reads
            # the episode so the hash is kept when the document exists.
            spans = [
                evidence_mod.verify(memory_path, source_episode, "")
                if source_episode else evidence_mod.reasoning("")
            ]
        new_claim = Claim(
            id=claim_id,
            text=claim_text,
            subject=entity_id,
            predicate=predicate_slug,
            object=object_raw,
            object_kind=object_kind or "node",
            observer=observer,
            context=context or "general",
            epistemic="explicit",
            source_trust=source_trust,
            confidence=confidence,
            valid_from=_date_from_episode_id(source_episode),
            source_episodes=[source_episode] if source_episode else [],
            origin=claim_origin,
            session_id=(session_id or "").strip() or None,
            evidence=spans,
            authored_by=(authored_by or "").strip() or None,
            expected_end=end,
            recorded_ts=(recorded_ts or "").strip() or None,
            call=write_trace.call_for(recorded_ts),
        )

        parsed = markdown_parser.parse(page)
        try:
            existing_claims = parse_claims(parsed.body, strict=True)
        except MalformedClaimsBlockError as exc:
            # Refuse to touch the page: with a lenient parse the corrupt block
            # would read as "no claims" and the rewrite below would wipe it.
            logger.error(f"corrupt ```claims block on {entity_id}, refusing to write: {exc}")
            return {
                "subject": subject_raw,
                "entity_id": entity_id,
                "claim_id": None,
                "action": "corrupt_claims_block",
                "observer": observer,
                "error": (
                    f"entity '{entity_id}' has an unparseable ```claims block; "
                    "repair it before writing claims (nothing was modified)"
                ),
            }

        settings = _ReconcileSettings(memory_path=memory_path)
        if phone_numbers.is_number_claim(new_claim) and any(
                c.predicate == phone_numbers.PREDICATE and c.valid_to is None
                and not phone_numbers.same_number(c.object, new_claim.object, settings) for c in existing_claims):
            # Ruling 55: asked here it would wait with no question (this door raises none), and an agent's word
            # closes no number. Said to the person, their own words change it through Sleep.
            phone_numbers.discard_unused(memory_path, phone_numbers.token_ids(new_claim.object)[0])
            return {"subject": subject_raw, "entity_id": entity_id, "claim_id": None, "action": "error",
                    "observer": observer,
                    "error": "This page holds a different number. A number changes only on the person's own words, so "
                             "nothing was written: tell them, and what they say will be read."}
        reconciled, nudges, audit = reconcile_stage3(
            [new_claim],
            {entity_id: existing_claims},
            settings,
            now_date=(today or date.today()).isoformat(),
            # Decay is Sleep's arithmetic, committed under `cicada` (G85) — never under the agent's write.
            decay=False,
        )
        # G113 — an agent's claim superseding or being rejected against the
        # page is feedback on that agent, same as in the Sleep pipeline.
        telemetry.record_audit(audit, subject_hint=entity_id, bank=memory_path.name, stage="reconcile")
        reconciled_claims = reconciled.get(entity_id, existing_claims)

        action = _determine_action(claim_id, reconciled_claims, nudges, audit)
        held_id: str | None = claim_id
        mine = True
        if action == "reinforced":
            # G204: the reply names the claim the page holds, and says whether this caller may withdraw it. The
            # surviving claim keeps its own author, origin and first session; this write only adds its session
            # and its evidence (`_reinforce`), so it is the earlier writer's claim, restated.
            held = _survivor(reconciled_claims, new_claim)
            held_id = held.id if held is not None else None
            mine = held is not None and owns(held, author=(authored_by or "agent"), origin=claim_origin)

        new_body = write_claims(parsed.body, reconciled_claims)
        if new_body != parsed.body:
            from api.services import replaced_facts

            try:   # a replaced value leaves Key Facts for History (owner 2026-11-07); never costs the claim
                new_body = replaced_facts.retire(parsed.frontmatter, new_body, existing_claims, reconciled_claims)
            except Exception:  # noqa: BLE001
                pass
            markdown_parser.write(page, parsed.frontmatter, new_body)

        # G61 — "here's where to check this fact". Attributed to the same
        # author the claim carries, so the entity page records WHO said to
        # look there. Phase 2 S1 (plan R-AC30): an item is a string or
        # {ref, access}; a malformed one is dropped, never an error — the claim
        # above is already written. A remote caller never names a local path.
        if sources:
            from api.services import fact_sources

            for ref, access in fact_sources.agent_items(sources, remote=claim_origin.startswith("remote:")):
                try:
                    fact_sources.add_source(
                        memory_path,
                        entity_id,
                        ref,
                        predicate=predicate_slug,
                        added_by=(new_claim.authored_by or "agent"),
                        access=access,
                        origin=claim_origin if (claim_origin or "").startswith("remote:") else None,
                        via_agent=True,
                    )
                except fact_sources.InvalidSource:
                    # A removed key, a full page or a ref with a secret: the claim above is already written and
                    # provenance never blocks memory, so the source alone is dropped (G61 S3-a).
                    continue

        return {
            "subject": subject_raw,
            "entity_id": entity_id,
            "claim_id": held_id,
            "action": action,
            "mine": mine,
            "observer": observer,
            "evidence": [e.to_dict() for e in spans],
            # `_ensure_subject_page` only ever resolves or creates
            # `entities/<id>.md`, so the page is always under `entities/`.
            "path": f"entities/{page.name}",
            "page_created": existing_page is None,
            "expected_end": end,
            "expected_end_ignored": bool(expected_end) and end is None,
        }
    except Exception as exc:  # never raise on a normal input
        # G199 fix round: the class and where, never the message (it can carry a path) nor the subject or predicate.
        from api.services import tool_contract

        logger.warning(f"agentic write_claim failed: {tool_contract.where(exc)}")
        return {
            "subject": subject_raw,
            "entity_id": None,
            "claim_id": None,
            "action": "error",
            "failed": True,
            "observer": observer,
            "error": f"it didn't work ({type(exc).__name__}); nothing was written",
        }


MAX_REASON_CHARS = 240
# Every stdio MCP claim written before G135 R-R11 carried this author: the
# reconcile shim's model name, stamped by `_stamp_new`. Any local agent could
# have written it, so any local agent may withdraw it (Q-R5) — but ONLY when
# its origin says stdio MCP. `_stamp_new` stamped the same placeholder on every
# claim that arrived without `authored_by` until F2-back R-B11, Telegram's user-stated
# `saved-because` among them, so the author alone does not mean "an agent
# wrote this" (final review, the T3 r1 M1 finding).
_LEGACY_MCP_AUTHOR = git_service.LEGACY_AGENT_AUTHOR
_LEGACY_MCP_ORIGIN = "mcp"


def owns(claim: Claim, *, author: str, origin: str | None) -> bool:
    """May this caller withdraw ``claim``? Only its own (G140 Q-R5).

    A remote connection owns exactly the claims stamped ``remote:<its id>``
    (R-R23); a local agent owns what its harness label authored, or the
    pre-G135 placeholder on a claim whose origin is ``mcp``, and never a
    remote app's. Nobody but the person
    withdraws a human claim — ``is_human`` is the same protection Stage 3
    gives it — and a Sleep claim's author is a model id, so it never matches.
    """
    if is_human(claim):
        return False
    claim_origin = claim.origin or ""
    if origin and origin.startswith("remote:"):
        return claim_origin == origin
    if claim_origin.startswith("remote:"):
        return False
    authored_by = claim.authored_by or ""
    if authored_by == _LEGACY_MCP_AUTHOR:
        return claim_origin == _LEGACY_MCP_ORIGIN
    if authored_by == git_service.AGENT_AUTHOR:
        # F2-back R-B10: `agent` is also the author of a deterministic writer's
        # assistant words (a folder's agent glob, a note-taker's to-dos), so the
        # unidentified-agent bucket owns only what an unidentified MCP agent wrote:
        # a claim (`mcp`) or a watch record (`agent/watch`) — final review F1, a
        # harness-less stdio client must still withdraw its own watch record.
        # Imported here because watch_record imports this module.
        from api.services.watch_record import ORIGIN as WATCH_ORIGIN

        return author == git_service.AGENT_AUTHOR and claim_origin in {_LEGACY_MCP_ORIGIN, WATCH_ORIGIN}
    return authored_by == author


def _withdrawal_record(target: Claim, claims: list[Claim], *, reason: str, author: str, origin: str | None,
                       session_id: str | None, spans: list, day: str, fallback_subject: str = "",
                       recorded_ts: str | None = None) -> Claim:
    """The born-closed `retracts` record that withdraws `target` (G140 Q-R5).

    Extracted from `retract_claim` so G141's `progress.withdraw` mints the
    same record for an event claim — one shape of "I take that back", however
    many writers can say it. `claims` is the page's fence (the prior-record
    count decides the id seed); nothing here mutates `target`.
    """
    # The record id must differ per withdrawal of the same id, or the second
    # record would collide with the first and `superseded_by` would point at
    # both. The first keeps the plain seed, so its id is what it always was.
    claim_id = target.id
    prior = sum(1 for c in claims if c.predicate == RETRACT_PREDICATE and c.object == claim_id)
    seed = claim_id if prior == 0 else f"{claim_id}\x00{prior}"
    return Claim(
        id=f"clm_retract_{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:8]}",
        text=reason,
        subject=target.subject or fallback_subject,
        predicate=RETRACT_PREDICATE,
        object=target.id,
        object_kind="literal",
        observer=target.observer,
        context=target.context,
        epistemic="explicit",
        source_trust=target.source_trust,
        confidence=1.0,
        valid_from=day,
        valid_to=day,
        supersedes=target.id,
        recorded_at=day,
        authored_by=author,
        origin=origin or target.origin,
        session_id=(session_id or "").strip() or None,
        evidence=spans,
        recorded_ts=(recorded_ts or "").strip() or None,
        call=write_trace.call_for(recorded_ts),
    )


@page_lock.locked
def retract_claim(
    memory_path: Path,
    subject: str,
    claim_id: str,
    *,
    reason: str,
    author: str,
    origin: str | None = None,
    session_id: str | None = None,
    evidence: list[dict] | None = None,
    today: date | None = None,
    recorded_ts: str | None = None,
) -> dict:
    """Withdraw one claim this caller wrote, keeping it as history (G140 Q-R5, R3 P7).

    Instinct forgets an explicit negation; Cicada only ever closed a claim
    when Sleep later extracted the correction, so an agent that recorded
    something wrong could not say so. This closes the TARGET the way Stage 3
    does (``valid_to`` = today, ``superseded_by`` = the record) and appends a
    RECORD claim that holds the why: ``predicate: retracts``, ``object`` = the
    target id, ``text`` = the reason, ``evidence`` = the caller's verified
    quotes (the person's "that's wrong") or ``reasoning``. The record is born
    closed (``valid_from == valid_to``) — history, never a current belief —
    and nothing is deleted. Never raises.
    """
    reason = " ".join(str(reason or "").split())[:MAX_REASON_CHARS]
    if not reason:
        return {"action": "error", "error": "a reason is required: say why the claim is wrong; nothing was changed"}
    memory_path = Path(memory_path)
    page = resolve_entity_file(memory_path, (subject or "").strip())
    if page is None or not page.exists():
        return {"action": "not_found", "error": f"no page for subject {subject!r}"}
    try:
        parsed = markdown_parser.parse(page)
        claims = parse_claims(parsed.body, strict=True)
    except MalformedClaimsBlockError as exc:
        return {"action": "error", "error": f"the page's claims block is unreadable ({exc}); nothing was changed"}
    except Exception as exc:  # noqa: BLE001 — a bad page is an error reply, never a crashed tool
        return {"action": "error", "error": f"the page could not be read ({type(exc).__name__}); nothing was changed"}
    # An id is minted from its fact (`_claim_id`), so withdraw → restate
    # leaves TWO claims with this id: the closed one and the open restatement.
    # Taking the first match answered "already closed" while the fact read as
    # current (final review) — the open copy is the one being withdrawn.
    same = [c for c in claims if c.id == claim_id]
    target = next((c for c in same if c.valid_to is None), same[0] if same else None)
    if target is None:
        return {"action": "not_found", "entity_id": page.stem, "error": f"no claim {claim_id!r} on {page.stem}"}
    if target.valid_to is not None:
        return {"action": "already_closed", "entity_id": page.stem, "claim_id": claim_id,
                "valid_to": target.valid_to}
    if not owns(target, author=author, origin=origin):
        # G204: said apart when this caller's session only restated it (its statement was folded in as support).
        restated = bool((session_id or "").strip()) and (session_id or "").strip() in target.all_session_ids()
        return {"action": "not_yours", "entity_id": page.stem, "claim_id": claim_id, "restated": restated}
    day = (today or date.today()).isoformat()
    spans = evidence_mod.verify_many(memory_path, evidence) or [evidence_mod.reasoning("")]
    record = _withdrawal_record(target, claims, reason=reason, author=author, origin=origin,
                                session_id=session_id, spans=spans, day=day, fallback_subject=page.stem,
                                recorded_ts=recorded_ts)
    target.valid_to = day
    target.superseded_by = record.id
    try:
        markdown_parser.write(page, parsed.frontmatter, write_claims(parsed.body, [*claims, record]))
    except OSError as exc:
        return {"action": "error", "error": f"the page could not be written ({type(exc).__name__}); nothing was changed"}
    return {"action": "retracted", "entity_id": page.stem, "claim_id": claim_id, "record_id": record.id,
            "path": f"entities/{page.name}", "evidence": [e.to_dict() for e in spans]}


def list_unprocessed_episodes(memory_path: Path, limit: int = 50, *, newest_first: bool = False,
                              only: list[str] | None = None) -> list[dict]:
    """Return ``[{id, title, content, revision}]`` for episodes with ``processed: false``, oldest first (the newest
    first with ``newest_first``). ``only`` (G207): just these ids, in the order given — a bare save, which no model
    reads (ruling 62), is left out of such a list.

    Missing ``processed`` key defaults to unprocessed (matches the episode
    schema's documented default). Never raises: a single malformed episode
    file is skipped, not fatal to the rest of the listing.
    """
    memory_path = Path(memory_path)
    episodes_dir = private_store.folder(memory_path)
    if not episodes_dir.exists():
        return []

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 50
    if limit <= 0:
        limit = 50

    out: list[dict] = []
    if only is not None:
        paths = [episodes_dir / f"{ep}.md" for ep in only if ep and "/" not in ep and ".." not in ep]
    else:
        paths = sorted(private_store.paths(episodes_dir, "*.md"), reverse=newest_first)
    for filepath in paths:
        try:
            if not filepath.is_file():
                continue
            parsed = markdown_parser.parse(filepath)
        except Exception as exc:
            logger.warning(f"skipping unreadable episode {filepath.name}: {exc}")
            continue
        fm = parsed.frontmatter or {}
        if fm.get("processed", False):
            continue
        if only is not None:
            from api.services import history_index

            if history_index.is_index_only(fm):
                continue
        out.append({
            "id": fm.get("id", filepath.stem),
            "title": sensitive_titles.title_shown(fm.get("title", filepath.stem), fm),
            "content": parsed.body,
            # The text the caller is handed, so its mark can retire exactly this and nothing newer (A01).
            "revision": episode_ids.body_revision(parsed.body),
        })
        if len(out) >= limit:
            break
    return out


REVISION_TAG_LENGTH = 12
"""How much of a revision ``cicada_pending`` shows; a caller may hand back that prefix or the whole hash."""


def revision_tag(revision: str) -> str:
    return revision[:REVISION_TAG_LENGTH]


@dataclass(frozen=True)
class MarkResult:
    """What an agent's mark did, id by id."""
    marked: list[str]
    changed: list[str]   # the text moved on since the revision the caller read: left for the next pass
    missing: list[str]   # no such episode, or no usable revision to check against


def _same_revision(current: str, given: str) -> bool:
    given = (given or "").strip().lower()
    return len(given) >= REVISION_TAG_LENGTH and current.startswith(given)


def mark_episodes_processed(memory_path: Path, revisions: Mapping[str, str], *, by: str = "agent") -> MarkResult:
    """Set ``processed: true`` on each named episode whose text is still the revision the caller read.

    ``revisions`` maps an episode id (frontmatter ``id``, falling back to the filename stem) to the revision
    :func:`list_unprocessed_episodes` handed back, or its first :data:`REVISION_TAG_LENGTH` characters. Under
    the episode lock the file is re-read and its body hashed (A01, the same check Sleep's retirement makes): a
    capture that appended turns after the agent read it is left unprocessed for the next pass instead of being
    retired unread. Never raises: an unreadable or unwritable file is skipped.

    ``by`` is stamped as ``processed_by`` beside the flag (G114 R6): a bare ``processed: true`` cannot say whether
    Sleep consolidated the episode or an agent marked it after its own lightweight pass. Sleep writes ``"sleep"``
    through its own marker; the MCP seam passes the harness name when it knows it.
    """
    wanted = {str(k): str(v or "") for k, v in (revisions or {}).items() if k}
    marked: list[str] = []
    changed: list[str] = []
    episodes_dir = private_store.folder(Path(memory_path))
    if wanted and episodes_dir.exists():
        for filepath in private_store.paths(episodes_dir, "*.md"):
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception as exc:
                logger.warning(f"skipping unreadable episode {filepath.name}: {exc}")
                continue
            ep_id = str((parsed.frontmatter or {}).get("id", filepath.stem))
            if ep_id not in wanted or ep_id in marked or ep_id in changed:
                continue
            try:
                # Re-read inside the episode lock (audit A01): a capture edit that landed since the scan is
                # kept, never reverted by this write, and never retired unread.
                with episode_ids.episode_lock(episodes_dir):
                    parsed = markdown_parser.parse(filepath)
                    if not _same_revision(episode_ids.body_revision(parsed.body), wanted[ep_id]):
                        changed.append(ep_id)
                        continue
                    fm = parsed.frontmatter or {}
                    fm["processed"] = True
                    fm["processed_by"] = (by or "").strip() or "agent"
                    markdown_parser.write(filepath, fm, parsed.body)
                marked.append(ep_id)
            except Exception as exc:
                logger.warning(f"could not mark {filepath.name} processed: {exc}")
    missing = [ep_id for ep_id in wanted if ep_id not in marked and ep_id not in changed]
    return MarkResult(marked=marked, changed=changed, missing=missing)


# --- the agent's own consolidation loop, as text (one body for the stdio server and the tool door) -----------------

def pending_text(memory_path: Path, limit, listed: dict[str, str], query=None) -> str:
    """``cicada_pending``: unprocessed episodes, each with the revision its mark must match, the newest first.
    ``query`` (G207): only the ones that match it, best first, by the word and vector legs recall's conversation
    excerpts use (``mcp_tools.unread_matches``); never logged. ``listed`` is the caller's session memory of what it
    was shown (the stdio process's own dict; the tool door's round-tripped state, G181 phase 2), updated in place."""
    try:
        limit = int(limit) if limit is not None else 50
    except (TypeError, ValueError):
        limit = 50

    query = query.strip() if isinstance(query, str) else ""
    if query:
        from api.services import mcp_tools

        episodes = list_unprocessed_episodes(memory_path, limit=limit,
                                             only=mcp_tools.unread_matches(memory_path, query, limit))[:limit]
        if not episodes:
            return "No unprocessed episodes match that query."
    else:
        episodes = list_unprocessed_episodes(memory_path, limit=limit, newest_first=True)
    if not episodes:
        return "No unprocessed episodes pending."

    lines = [f"{len(episodes)} unprocessed episode(s):"]
    for ep in episodes:
        ep_id = str(ep.get("id"))
        listed[ep_id] = ep["revision"]
        snippet = (ep.get("content") or "")[:300].strip().replace("\n", " ")
        lines.append(f"- `{ep_id}` (rev `{revision_tag(ep['revision'])}`), {ep.get('title', '')}: {snippet}")
    return "\n".join(lines)


def mark_processed_text(memory_path: Path, episode_ids, revisions, listed: Mapping[str, str], harness: str | None) -> str:
    """``cicada_mark_processed``: flip ``processed: true`` only where the text is still the revision the agent read —
    the one passed in ``revisions``, else the one ``listed`` this session; an id with neither is refused rather than
    retired unchecked (audit A01). ``processed_by`` is the harness, or ``agent`` for a client that named none."""
    if not isinstance(episode_ids, list) or not episode_ids:
        return "episode_ids is required (a non-empty array of episode ids)."
    given = revisions if isinstance(revisions, dict) else {}

    checks: dict[str, str] = {}
    unlisted: list[str] = []
    for raw in episode_ids:
        ep_id = str(raw or "").strip()
        if not ep_id:
            continue
        revision = str(given.get(ep_id) or listed.get(ep_id) or "")
        if revision:
            checks[ep_id] = revision
        else:
            unlisted.append(ep_id)

    harness = (harness or "").strip()
    by = harness if harness and harness != "unknown" else "agent"
    result = mark_episodes_processed(memory_path, checks, by=by)
    lines = [f"Marked {len(result.marked)} episode(s) as processed (processed_by: {by})."]
    if result.changed:
        lines.append("Not marked, changed since you listed them (new turns arrived): "
                     + ", ".join(f"`{i}`" for i in result.changed)
                     + ". Run cicada_pending again, consolidate what is new, then mark them.")
    if unlisted:
        lines.append("Not marked, not listed by cicada_pending in this session and no rev given: "
                     + ", ".join(f"`{i}`" for i in unlisted) + ". List them with cicada_pending first.")
    if result.missing:
        lines.append("Not found: " + ", ".join(f"`{i}`" for i in result.missing) + ".")
    return "\n".join(lines)
