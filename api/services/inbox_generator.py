"""Stage 5: Inbox Generation, Clarification Queue & Versioning."""

import asyncio
import re
from datetime import date
from pathlib import Path

import yaml
from loguru import logger

from api.services import fading_close, inbox_questions, markdown_parser, predicates, text_fold, web_settle
from api.services.conflict_resolver import apply_changes

# Options with no claim behind them (the synthetic "both"/"neither" rows) always
# sort last, so a merged-in competing value lands among the real answers.
_SYNTHETIC_KEYS = {"both", "neither"}


def dedup_key(kind: str, fm: dict) -> tuple[str, str]:
    """The open-item identity for a kind (§2.2).

    - ``conflict``          -> ``(entity_id, predicate)``; entity-path conflicts
      carry no predicate and key on the literal ``"description"``.
    - ``clarification``     -> ``(entity_id, uncertainty_type)``
    - ``merge_suggestion``  -> the **sorted** pair of entity ids, so the same
      duplicate pair keys identically regardless of which side was seen first.
    - anything else         -> ``(entity_id, "")``
    """
    entity_id = str(fm.get("entity_id", "") or "")
    if kind == "conflict":
        return (entity_id, str(fm.get("predicate", "") or "description"))
    if kind == "clarification":
        return (entity_id, str(fm.get("uncertainty_type", "") or ""))
    if kind == "merge_suggestion":
        other = str(fm.get("merge_target_hint", "") or "")
        pair = sorted([entity_id, other])
        return (pair[0], pair[1])
    return (entity_id, "")


def find_open(
    memory_path: Path, kind: str, entity_id: str, predicate: str | None = None
) -> Path | None:
    """Return the open (``status: pending``) item of ``kind`` on the same key.

    ``predicate`` carries the second key component for every kind: the
    predicate for conflicts, the uncertainty type for clarifications, the OTHER
    entity id for merge suggestions. Returns the OLDEST match (lowest inbox
    number) so a collision always merges into the original question.
    """
    inbox_dir = memory_path / "inbox"
    if not inbox_dir.exists():
        return None
    target = dedup_key(
        kind,
        {
            "entity_id": entity_id,
            "predicate": predicate,
            "uncertainty_type": predicate,
            "merge_target_hint": predicate,
        },
    )
    for filepath in sorted(inbox_dir.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(filepath).frontmatter
        except Exception:
            continue
        if str(fm.get("kind", "")) != kind:
            continue
        if str(fm.get("status", "pending") or "pending") != "pending":
            continue
        if dedup_key(kind, fm) == target:
            return filepath
    return None


class DecayBudget:
    """One cycle's allowance of NEW decay items, shared by both writers.

    The entity path (:func:`generate`) and the claim path
    (:func:`write_claim_nudges`) draw on the same budget, so the cap holds
    across them. An entity that already holds an open decay item is refreshed
    and costs nothing. An entity the cap turns away is remembered in
    ``deferred`` and reported, never silently dropped: it is still below the
    threshold, so the next cycle raises it again. ``cap=None`` is unlimited.
    """

    def __init__(self, cap: int | None = None):
        self.cap = None if cap is None else max(0, int(cap))
        self.written = 0
        self.refreshed = 0
        self.deferred: set[str] = set()

    def remaining(self) -> int | None:
        return None if self.cap is None else max(0, self.cap - self.written)


def _open_decay_items(inbox_dir: Path) -> dict[str, Path]:
    """``{entity_id: oldest open decay item}`` — one scan, so a batch of
    nudges is not O(nudges x inbox files). The same key ``find_open`` uses for
    kind ``decay`` (``(entity_id, "")``); a deferred item is still open."""
    out: dict[str, Path] = {}
    for filepath in sorted(inbox_dir.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(filepath).frontmatter
        except Exception:
            continue
        if str(fm.get("kind", "")) != "decay":
            continue
        if str(fm.get("status", "pending") or "pending") != "pending":
            continue
        out.setdefault(str(fm.get("entity_id", "") or ""), filepath)
    return out


def _open_fold_items(inbox_dir: Path) -> dict[tuple[str, str], Path]:
    """``{(raw_slug, canonical): oldest open normalization item}`` — one scan.

    G98/G115: a fold is one question per pair per bank, whichever page or claim
    raised it, so the key is the pair (:func:`predicates.fold_key`), never the
    entity. A deferred item is still open."""
    out: dict[tuple[str, str], Path] = {}
    for filepath in sorted(inbox_dir.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(filepath).frontmatter
        except Exception:
            continue
        if str(fm.get("kind", "")) != "normalization":
            continue
        if str(fm.get("status", "pending") or "pending") != "pending":
            continue
        key = predicates.fold_key(str(fm.get("raw_predicate") or ""), str(fm.get("canonical_predicate") or ""))
        if key[0] and key[1]:
            out.setdefault(key, filepath)
    return out


def fold_claims(fm: dict) -> list[tuple[str, str]]:
    """Every ``(entity_id, claim_id)`` a normalization item covers: the claim
    that opened it, then the ones later batches folded the same way
    (``covered_claims``), in order, no repeats. A "wrong fold" answer repoints
    all of them (:func:`inbox_service._resolve_normalization`)."""
    out: list[tuple[str, str]] = []
    rows = [{"entity_id": fm.get("entity_id"), "claim_id": fm.get("claim_id")},
            *[r for r in (fm.get("covered_claims") or []) if isinstance(r, dict)]]
    for row in rows:
        pair = (str(row.get("entity_id") or "").strip(), str(row.get("claim_id") or "").strip())
        if pair[0] and pair[1] and pair not in out:
            out.append(pair)
    return out


def _cover_fold(path: Path, refs: list[tuple[str, str]], today: str) -> None:
    """Record more claims folded by an already-open pair, instead of a new item."""
    parsed = markdown_parser.parse(path)
    fm = parsed.frontmatter
    have = fold_claims(fm)
    fresh = [r for r in refs if r not in have]
    if not fresh:
        return
    covered = [r for r in (fm.get("covered_claims") or []) if isinstance(r, dict)]
    covered += [{"entity_id": e, "claim_id": c} for e, c in fresh]
    fm["covered_claims"] = covered
    fm["updated_date"] = today
    markdown_parser.write(path, fm, parsed.body)


def decay_claim_ids(fm: dict) -> list[str]:
    """Every claim a decay item covers: the one that opened it (``claim_id``)
    then the ones its later refreshes named (``claim_ids``), in order, no
    repeats. One item is one question about the page, so a ``keep`` answer is a
    verdict on all of them, not only the first (:func:`inbox_service._resolve_decay`)."""
    out: list[str] = []
    for cid in [fm.get("claim_id"), *(fm.get("claim_ids") or [])]:
        cid = str(cid or "").strip()
        if cid and cid not in out:
            out.append(cid)
    return out


def _refresh_decay_item(
    path: Path, new_confidence: float, today: str, claim_id: str | None = None
) -> bool:
    """Bump an open decay item instead of raising a second one: its priority
    (the decayed confidence the card shows) follows the page, and
    ``updated_date`` says it was seen again. ``created_date`` and the item id
    stay, so the question keeps its age. A fading claim the nudge names joins
    the item's ``claim_ids``, so the person's answer reaches every claim the
    question covered. Written only when something moved, so an idle night does
    not dirty the inbox. Returns True when it wrote."""
    parsed = markdown_parser.parse(path)
    fm = parsed.frontmatter
    priority = round(float(new_confidence or 0), 4)
    covered = decay_claim_ids(fm)
    joined = str(claim_id or "").strip()
    add_claim = bool(joined) and joined not in covered
    if (
        fm.get("priority") == priority
        and str(fm.get("updated_date", "")) == today
        and not add_claim
    ):
        return False
    fm["priority"] = priority
    fm["updated_date"] = today
    if add_claim:
        # `claim_id` stays the lowest-confidence claim that opened the item;
        # an entity-path item has none, so its first claim nudge fills it.
        if not fm.get("claim_id"):
            fm["claim_id"] = joined
        else:
            fm["claim_ids"] = [c for c in covered if c != fm.get("claim_id")] + [joined]
    markdown_parser.write(path, fm, parsed.body)
    return True


def _admit_decay(
    nudges: list[dict], open_items: dict[str, Path], budget: DecayBudget, held: set[str] = frozenset()
) -> set[int]:
    """Which decay nudges may open a NEW item this cycle: the ``id()`` of one
    nudge per entity that has no open item, lowest confidence first, at most
    the budget's remaining allowance. The rest are counted in
    ``budget.deferred`` by the caller when it reaches them. A page ``held``
    (ruling 105 (1), :func:`fading_close.held`) opens none and is not deferred."""
    best: dict[str, dict] = {}
    for n in nudges:
        if n.get("action") != "decay_nudge":
            continue
        entity_id = str(n.get("id", "") or "")
        if entity_id in open_items or entity_id in held:
            continue
        cur = best.get(entity_id)
        if cur is None or float(n.get("new_confidence", 0) or 0) < float(cur.get("new_confidence", 0) or 0):
            best[entity_id] = n
    ranked = sorted(best.values(), key=lambda n: (float(n.get("new_confidence", 0) or 0), str(n.get("id", ""))))
    room = budget.remaining()
    if room is not None:
        ranked = ranked[:room]
    return {id(n) for n in ranked}


#: The field an option appended by one re-raise carries: the key of the first option that re-raise appended, so the
#: two sides of one contradiction stay paired (`_counterpart`).
RAISED_WITH = "raised_with"


_NEGATION = re.compile(r"\b(?:no|not|never|none|without|lacks?|cannot)\b|n't\b", re.IGNORECASE)


def near_duplicate(a: str, b: str) -> bool:
    """Two answer labels that say the same thing in other words (2026-10-27): their subject words (folded, stemmed,
    function words and numbers dropped, ``text_fold.subject_terms``) are the same — "Already in production" / "Already
    shipped to production" — or one holds all of the other's two or more — "Lock in review" / "Lock review still open".
    Never when only one of them is negated ("takes the lock" / "takes no lock"), and never two labels with no
    subject word ("1,234" is not "2,000"). One shared word is not enough: "AI agent" is not "Agent harness"."""
    x, y = text_fold.subject_terms(a), text_fold.subject_terms(b)
    if not x or not y:
        return False
    if bool(_NEGATION.search(a or "")) != bool(_NEGATION.search(b or "")):
        return False
    if x == y:
        return True
    small, big = sorted((x, y), key=len)
    return len(small) >= 2 and small <= big


def _side(option: dict) -> str:
    return str(option.get("key", ""))[:1]


def _counterpart(existing: list[dict], option: dict) -> dict | None:
    """The other side of the contradiction ``option`` was raised in: the option appended with it (``raised_with``), else
    — an option written before that field — the one on the other side (``a``/``b``) first seen the same day, the one
    with as many ``x`` in its key first ("ax" ↔ "bx"). ``None`` when there is no single one."""
    real = [o for o in existing if str(o.get("key")) not in _SYNTHETIC_KEYS and o is not option]
    group = option.get(RAISED_WITH)
    if group:
        same = [o for o in real if o.get(RAISED_WITH) == group]
        return same[0] if len(same) == 1 else None
    seen = str(option.get("observed_at") or "")
    other = [o for o in real if _side(o) != _side(option) and not o.get(RAISED_WITH)
             and str(o.get("observed_at") or "") == seen]
    if len(other) > 1:
        width = len(str(option.get("key", "")))
        other = [o for o in other if len(str(o.get("key", ""))) == width]
    return other[0] if len(other) == 1 else None


def joined_options(existing: list[dict], incoming_all: list[dict], prose: bool) -> dict[int, dict]:
    """Which incoming answers are an answer the open question already has: ``id(incoming) -> the open answer``.

    The same label (case-insensitive) always joins. A description question's answers are prose, so one that says what an
    open one says (:func:`near_duplicate`), or is the other side of a contradiction an open answer was raised in
    (:func:`_counterpart`), joins too. A claim conflict's answers are values: only the exact label joins."""
    by_label = {str(o.get("label", "")).strip().lower(): o for o in existing}
    joined: dict[int, dict] = {}
    for incoming in incoming_all:
        current = by_label.get(str(incoming["label"]).strip().lower())
        if current is not None:
            joined[id(incoming)] = current
    if prose:
        real = [o for o in existing if str(o.get("key")) not in _SYNTHETIC_KEYS]
        for incoming in incoming_all:
            if id(incoming) in joined or str(incoming.get("key")) in _SYNTHETIC_KEYS:
                continue
            near = [o for o in real if _side(o) == _side(incoming)
                    and near_duplicate(incoming["label"], str(o.get("label", "")))
                    and o not in joined.values()]
            if near:
                joined[id(incoming)] = near[0]
        anchors = [(inc, joined[id(inc)]) for inc in incoming_all if id(inc) in joined]
        for incoming in incoming_all:
            if id(incoming) in joined or str(incoming.get("key")) in _SYNTHETIC_KEYS:
                continue
            for anchor_in, anchor_open in anchors:
                if _side(anchor_in) == _side(incoming):
                    continue
                partner = _counterpart(existing, anchor_open)
                if partner is not None and partner not in joined.values():
                    joined[id(incoming)] = partner
                    break
    return joined


#: At most this many open description questions on one page at once (owner 2026-11-06: a new contradiction opens its
#: own question). Past it a new answer folds into the newest, as before.
MAX_OPEN_CONTRADICTIONS = 4


def find_all_open(memory_path: Path, kind: str, entity_id: str, predicate: str | None = None) -> list[Path]:
    """Every open item of ``kind`` on the same key, oldest first (:func:`find_open` returns only the first)."""
    inbox_dir = memory_path / "inbox"
    if not inbox_dir.exists():
        return []
    target = dedup_key(kind, {"entity_id": entity_id, "predicate": predicate, "uncertainty_type": predicate,
                              "merge_target_hint": predicate})
    found: list[Path] = []
    for filepath in sorted(inbox_dir.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(filepath).frontmatter
        except Exception:
            continue
        if (str(fm.get("kind", "")) == kind and str(fm.get("status", "pending") or "pending") == "pending"
                and dedup_key(kind, fm) == target):
            found.append(filepath)
    return found


def fold_into_open(memory_path: Path, kind: str, entity_id: str, predicate: str, new_options: list[dict],
                   today: str) -> bool:
    """Fold competing values into the open question for a key, or say there is none to fold into (False).

    A claim conflict has one open question per key, as before. A description conflict is prose: an answer that joins an
    open question's (:func:`joined_options`) joins it, and one that joins none is a NEW contradiction, which opens its
    own question (owner 2026-11-06) rather than piling its answers on an unrelated pair — until the page holds
    :data:`MAX_OPEN_CONTRADICTIONS`, then it folds into the newest."""
    opens = find_all_open(memory_path, kind, entity_id, predicate)
    if not opens:
        return False
    if predicate != "description" or kind != "conflict":
        merge_options_into(opens[0], new_options, today)
        return True
    incoming = [o for o in inbox_questions.normalize_options(new_options)
                if str(o.get("label", "")).strip() and str(o.get("key")) not in _SYNTHETIC_KEYS]
    for path in opens:
        existing = inbox_questions.normalize_options(markdown_parser.parse(path).frontmatter.get("options"))
        if incoming and joined_options(existing, incoming, True):
            merge_options_into(path, new_options, today)
            return True
    if incoming and len(opens) < MAX_OPEN_CONTRADICTIONS:
        return False
    merge_options_into(opens[-1], new_options, today)
    return True


def merge_options_into(path: Path, new_options: list[dict], today: str) -> bool:
    """Merge competing values into an already-open question (§2.2).

    A value already present (matched case-insensitively on ``label``) has its
    ``last_referenced`` bumped and its ``claim_id`` refreshed; a value not
    present is appended with a fresh unique key, ahead of the synthetic
    ``both``/``neither`` rows. ``question`` and ``created_date`` are preserved;
    ``updated_date`` is set to ``today``. Returns whether anything changed.

    A description question (its answers are prose, not claim values) is re-raised in new words most nights, and each
    re-raise used to append one more near-identical pair (``a, b, ax, bx, axx, bxx …``, 2026-10-27). There, an
    answer that says what an open one says (:func:`near_duplicate`) is that answer; and when one side of a re-raised
    pair is an open answer, its other side is that answer's counterpart (:func:`_counterpart`) — "Final beta
    weeks" beside "Already shipped to production" is the "Still in the beta" raised beside "Already in production". Both only bump
    the open answer, whose label the person already saw stays. A claim conflict's answers are values ("MongoDB",
    "Supahost"): only the exact label joins, because two values are two answers.
    """
    parsed = markdown_parser.parse(path)
    fm = parsed.frontmatter
    existing = inbox_questions.normalize_options(fm.get("options"))
    by_label = {str(o.get("label", "")).strip().lower(): o for o in existing}
    used_keys = {str(o.get("key", "")) for o in existing}
    changed = False
    prose = str(fm.get("predicate") or "description") == "description"

    incoming_all = [o for o in inbox_questions.normalize_options(new_options) if str(o.get("label", "")).strip()]
    joined = joined_options(existing, incoming_all, prose)
    group = None
    for incoming in incoming_all:
        label = str(incoming.get("label", "")).strip()
        current = joined.get(id(incoming))
        if current is not None:
            bumped = incoming.get("last_referenced") or incoming.get("observed_at")
            if bumped and str(bumped) > str(current.get("last_referenced") or ""):
                current["last_referenced"] = str(bumped)
                changed = True
            # Always adopt the incoming claim id, never only when missing:
            # Stage-1 claim ids are date-keyed, so the same value re-mentioned
            # on a later day arrives as a DIFFERENT open claim. Keeping the old
            # (often already-closed) id would leave the option ageing forever
            # while being mentioned daily, and would make a later resolution
            # close a dead claim while the live one stayed open.
            if incoming.get("claim_id") and incoming["claim_id"] != current.get(
                "claim_id"
            ):
                current["claim_id"] = incoming["claim_id"]
                changed = True
            continue
        option = dict(incoming)
        key = str(option.get("key", "")) or "x"
        while key in used_keys:
            key += "x"
        option["key"] = key
        used_keys.add(key)
        if prose and key not in _SYNTHETIC_KEYS:
            group = group or key
            option[RAISED_WITH] = group
        existing.append(option)
        by_label[label.lower()] = option
        changed = True

    if not changed:
        return False

    real = [o for o in existing if str(o.get("key")) not in _SYNTHETIC_KEYS]
    synthetic = [o for o in existing if str(o.get("key")) in _SYNTHETIC_KEYS]
    fm["options"] = real + synthetic
    fm["updated_date"] = today
    markdown_parser.write(path, fm, parsed.body)
    return True


async def generate(
    changes: list[dict],
    skills: list[dict],
    memory_path: Path,
    relationships: list[dict] | None = None,
    decay_budget: DecayBudget | None = None,
) -> None:
    """Stage 5's page writes, in a worker thread: every line below is file I/O and YAML over the
    pages a batch touched (the whole bank in a drain's decay batch), and on the event loop it froze
    every request — ``GET /sleep/status`` included — for seconds per batch."""
    await asyncio.to_thread(_generate_sync, changes, skills, memory_path, relationships, decay_budget)


def _generate_sync(
    changes: list[dict],
    skills: list[dict],
    memory_path: Path,
    relationships: list[dict] | None = None,
    decay_budget: DecayBudget | None = None,
) -> None:
    """Generate inbox items, apply entity changes, persist relationships.

    ``skills`` are Stage 4's GROUNDED changes (``skill_grounding.ground``): written by the same
    ``apply_changes`` as every other page, with a ``draws on`` edge to each evidence page (G112).

    A ``decay_nudge`` is deduplicated against the OPEN decay items — an entity
    that already has one is refreshed, not asked about again — and new ones
    draw on ``decay_budget`` (the cycle's cap, shared with
    :func:`write_claim_nudges`; ``None`` = unlimited).
    """
    budget = decay_budget if decay_budget is not None else DecayBudget()
    inbox_dir = memory_path / "inbox"
    entities_dir = memory_path / "entities"
    inbox_dir.mkdir(parents=True, exist_ok=True)

    # Apply entity file changes (create, update, archive, decay), the grounded skills last
    apply_changes([*changes, *skills], memory_path)
    if skills:
        from api.services import skill_grounding
        relationships = [*(relationships or []), *skill_grounding.edges(skills)]

    # Persist relationships to graph_edges.yaml (merge with existing)
    if relationships:
        _write_graph_edges(memory_path, relationships)

    # Also update each entity's `related` field based on new relationships
    if relationships:
        _update_related_fields(entities_dir, relationships)

    # Generate inbox items for decay and conflict changes. Seed from max-id+1
    # so deletions (resolved items) never cause an id collision — the old bug
    # used len(glob), which reset after files were removed.
    next_num = _next_inbox_num(inbox_dir)
    open_decay = _open_decay_items(inbox_dir) if any(
        c.get("action") == "decay_nudge" for c in changes
    ) else {}
    held = fading_close.held(memory_path, changes) if any(
        c.get("action") == "decay_nudge" for c in changes) else set()
    admitted = _admit_decay(changes, open_decay, budget, held)
    turned_away: set[str] = set()
    today = str(date.today())

    for change in changes:
        action = change.get("action", "")

        if action == "decay_nudge":
            entity_id = change["id"]
            new_confidence = float(change.get("new_confidence", 0) or 0)
            existing = open_decay.get(entity_id)
            if existing is not None:
                if _refresh_decay_item(existing, new_confidence, today):
                    budget.refreshed += 1
                continue
            if entity_id in held:
                continue   # ruling 105 (1): its check closed unanswered and it has not faded further since
            if id(change) not in admitted:
                turned_away.add(entity_id)
                continue
            entity_path = entities_dir / f"{entity_id}.md"
            entity_name = entity_id.replace("-", " ").title()
            if entity_path.exists():
                parsed = markdown_parser.parse(entity_path)
                entity_name = parsed.frontmatter.get("name", entity_name)

            item_id = f"inbox-{next_num:03d}"
            next_num += 1
            frontmatter = {
                "kind": "decay",
                "required_input": "choice",
                "status": "pending",
                "priority": new_confidence,
                "entity_id": entity_id,
                "entity_name": entity_name,
                "title": f"No recent mentions of {entity_name}",
                "created_date": str(date.today()),
                "options": None,
            }
            body = (
                f"{entity_name} hasn't been mentioned recently and its confidence "
                f"has dropped to {new_confidence:.2f}. "
                f"Should we keep tracking it or archive it?"
            )
            markdown_parser.write(inbox_dir / f"{item_id}.md", frontmatter, body)
            open_decay[entity_id] = inbox_dir / f"{item_id}.md"
            budget.written += 1

        elif action == "conflict_nudge":
            entity_id = change["id"]
            entity_name = change.get("entity", {}).get("name", entity_id.replace("-", " ").title())
            # G61 phase 2 S0: no hint is stored — it is served at read (fact_sources.served_hint).
            if fold_into_open(memory_path, "conflict", entity_id, "description", change.get("options") or [],
                              str(date.today())):
                continue
            item_id = f"inbox-{next_num:03d}"
            next_num += 1
            frontmatter = {
                "kind": "conflict",
                "required_input": "choice",
                "status": "pending",
                "priority": 0.8,
                "entity_id": entity_id,
                "entity_name": entity_name,
                "title": change.get("question") or f"Conflicting information about {entity_name}",
                "created_date": str(date.today()),
                "options": change.get("options", []),
                "predicate": "description",
                "question": change.get("question"),
                "allow_other": True,
                "allow_defer": True,
                # G97: `conflict_resolver` already puts the raising episode on
                # the change (`conflict_resolver.py:137`); the entity path used
                # to drop it at the write, so the card had no cause to show.
                "source_episode": change.get("source_episode") or None,
            }
            body = change.get("conflict_context", f"New information conflicts with existing data for {entity_name}.")
            markdown_parser.write(inbox_dir / f"{item_id}.md", frontmatter, body)

    # An entity a lower-confidence sibling nudge already opened is not deferred.
    budget.deferred |= {e for e in turned_away if e not in open_decay}


def write_claim_nudges(
    nudges: list[dict], memory_path: Path, decay_budget: DecayBudget | None = None
) -> dict:
    """Fold M5f Stage-3 claim-reconciler nudges into the inbox (additive).

    The claim reconciler (``claim_reconciler.reconcile_stage3``) emits nudges in
    the inbox-generator change shape: ``conflict_nudge`` (hard, single-valued
    contradiction), ``divergence_nudge`` (soft — an agent extraction disagrees
    with a protected human claim; the human stays authoritative), and
    ``normalization_audit`` (a predicate was auto-folded — D2 mandatory). Plus the
    per-epistemic decay ``decay_nudge``. This writer turns each into a companion-app
    inbox item, **reusing the same ``inbox-NNN`` allocator** so it never collides
    with the legacy entity-path nudges written earlier in the same Stage 5.

    Returns ``{"written": n, "merged": m, "skipped_multi_valued": s,
    "skipped_confirmed_folds": f}`` —
    ``written`` counts inbox items newly created, ``merged`` counts conflict
    nudges folded into an already-open item on the same ``(entity, predicate)``
    key (and fold nudges recorded on the open question for their pair) instead
    of spawning a duplicate, ``skipped_multi_valued`` counts conflict nudges
    dropped by the G98 rule below, and ``skipped_confirmed_folds`` counts fold
    nudges for a pair the person already confirmed. A subject without an entity
    page still gets a nudge (the page may be promoted next cycle).

    **A predicate fold is deduplicated by pair (G98/G115).** One question per
    ``(raw -> canonical)`` pair per bank: a later claim folded the same way is
    added to the open item's ``covered_claims``, and a pair the person confirmed
    (``_predicates.yaml`` ``confirmed_folds``) writes nothing.

    **Decay is deduplicated by entity.** A ``decay_nudge`` is one question about
    the page ("Still tracking X?"), however many of its claims are fading, and
    the answer acts on the page — so an entity holding an open decay item is
    refreshed, never given a second one, and a
    batch of claim nudges on one page opens at most one item, keyed to its
    lowest-confidence claim. New items draw on ``decay_budget`` (the cycle's
    cap, shared with :func:`generate`); the entities it turned away are counted in
    ``decay_budget.deferred`` — they raise again next cycle.
    """
    budget = decay_budget if decay_budget is not None else DecayBudget()
    if not nudges:
        return {"written": 0, "merged": 0, "skipped_multi_valued": 0, "skipped_confirmed_folds": 0,
                "skipped_bookkeeping": 0}
    inbox_dir = memory_path / "inbox"
    entities_dir = memory_path / "entities"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    next_num = _next_inbox_num(inbox_dir)
    written = 0
    merged = 0
    skipped_multi = 0
    skipped_bookkeeping = 0
    decay_refreshed = 0
    open_decay = _open_decay_items(inbox_dir) if any(
        n.get("action") == "decay_nudge" for n in nudges
    ) else {}
    held = fading_close.held(memory_path, nudges) if any(
        n.get("action") == "decay_nudge" for n in nudges) else set()
    admitted = _admit_decay(nudges, open_decay, budget, held)
    has_folds = any(n.get("action") == "normalization_audit" for n in nudges)
    open_folds = _open_fold_items(inbox_dir) if has_folds else {}
    confirmed = predicates.confirmed_folds(memory_path) if has_folds else {}
    skipped_confirmed = 0
    turned_away: set[str] = set()
    lowest: dict[str, float] = {}   # entity -> lowest confidence seen this call
    today = str(date.today())

    for nudge in nudges:
        action = nudge.get("action", "")
        entity_id = str(nudge.get("id", "") or "")
        entity_name = nudge.get("entity", {}).get(
            "name", entity_id.replace("-", " ").title()
        )
        # Prefer the page's display name when it exists.
        entity_path = entities_dir / f"{entity_id}.md"
        if entity_path.exists():
            try:
                entity_name = markdown_parser.parse(entity_path).frontmatter.get(
                    "name", entity_name
                )
            except Exception:
                pass

        if action == "conflict_nudge":
            predicate = str(nudge.get("predicate", "") or "description")
            # G61 phase 2 S0: no hint is stored — it is served at read (fact_sources.served_hint).
            # G98 (2026-09-03 evidence): a predicate the vocabulary marks
            # multi-valued never opens a conflict — seven true `uses` values
            # are a set, not a contradiction. The reconciler already gates on
            # its cardinality oracle; this is the belt for a legacy caller or a
            # bank map that predates the seed. Counted, never silent.
            if predicates.cardinality(memory_path, predicate) == "multi":
                skipped_multi += 1
                continue
            if web_settle.own_bookkeeping(entity_id, predicate):
                # Owner 2026-11-06: Cicada's own counters are never asked; the page keeps the reading it has.
                skipped_bookkeeping += 1
                continue
            if fold_into_open(memory_path, "conflict", entity_id, predicate, nudge.get("options") or [],
                              str(date.today())):
                merged += 1
                continue
            kind, priority, required = "conflict", 0.8, "choice"
            title = nudge.get("question") or f"Conflicting beliefs about {entity_name}"
        elif action == "divergence_nudge":
            kind, priority, required = "divergence", 0.5, "choice"
            # Ruling 55: a number's question says what it asks; the others keep their title.
            title = nudge.get("question") or f"I'm reading something different about {entity_name}"
        elif action == "normalization_audit":
            # G98/G115: one question per (raw -> canonical) pair per bank. A pair
            # the person confirmed is never asked again; a pair with an open
            # question gains this claim on it (merged), never a second file.
            fold = predicates.fold_key(
                str(nudge.get("raw_predicate") or ""), str(nudge.get("canonical_predicate") or "")
            )
            known = bool(fold[0] and fold[1])  # a legacy nudge may carry no pair
            if known and fold[0] == fold[1]:
                continue
            if known and confirmed.get(fold[0]) == fold[1]:
                skipped_confirmed += 1
                continue
            if known and fold in open_folds:
                _cover_fold(open_folds[fold], fold_claims({**nudge, "entity_id": entity_id}), today)
                merged += 1
                continue
            kind, priority, required = "normalization", 0.3, "choice"
            title = f"Confirm a predicate fold for {entity_name}"
        elif action == "decay_nudge":
            confidence = float(nudge.get("new_confidence", 0) or 0)
            confidence = min(confidence, lowest.get(entity_id, confidence))
            lowest[entity_id] = confidence
            existing = open_decay.get(entity_id)
            if existing is not None:
                if _refresh_decay_item(
                    existing, confidence, today, str(nudge.get("claim_id") or "")
                ):
                    decay_refreshed += 1
                continue
            if entity_id in held:
                continue   # ruling 105 (1): its check closed unanswered and it has not faded further since
            if id(nudge) not in admitted:
                turned_away.add(entity_id)
                continue
            kind, priority, required = "decay", confidence, "choice"
            title = f"No recent mentions of {entity_name}"
        else:
            continue

        item_id = f"inbox-{next_num:03d}"
        next_num += 1
        frontmatter = {
            "kind": kind,
            "required_input": required,
            "status": "pending",
            "priority": priority,
            "entity_id": entity_id,
            "entity_name": entity_name,
            "title": title,
            "created_date": str(date.today()),
            "options": nudge.get("options"),
            # G60 question object (present on conflicts; absent elsewhere).
            "predicate": nudge.get("predicate"),
            "question": nudge.get("question"),
            "allow_other": bool(nudge.get("allow_other", False)),
            "allow_defer": bool(nudge.get("allow_defer", False)),
            # claim provenance so the companion app can resolve a specific belief.
            "claim_id": nudge.get("claim_id"),
            "existing_claim_id": nudge.get("existing_claim_id"),
            # G97: the conversation that raised this question, persisted so the
            # card's cause survives the claim being closed later.
            "source_episode": nudge.get("source_episode"),
            "trigger": nudge.get("trigger", "sleep/conflict_resolution"),
            # G113 slice 3 — "normalization"-only; null for every other kind,
            # the same way `predicate`/`question` already go null for
            # kinds that don't use them (`markdown_parser.write` does not
            # strip `None` values, and that's fine and consistent).
            "raw_predicate": nudge.get("raw_predicate"),
            "canonical_predicate": nudge.get("canonical_predicate"),
        }
        if kind == "normalization" and nudge.get("covered_claims"):
            # G98/G115: the other claims Stage 3 kept under this fold, repointed too on "wrong fold".
            frontmatter["covered_claims"] = [
                {"entity_id": e, "claim_id": c}
                for e, c in fold_claims({**nudge, "entity_id": entity_id})[1:]
            ]
        body = nudge.get("conflict_context") or (
            f"{entity_name} hasn't been mentioned recently; confidence dropped to "
            f"{float(nudge.get('new_confidence', 0) or 0):.2f}."
            if action == "decay_nudge"
            else f"Review beliefs about {entity_name}."
        )
        markdown_parser.write(inbox_dir / f"{item_id}.md", frontmatter, body)
        written += 1
        if kind == "decay":
            open_decay[entity_id] = inbox_dir / f"{item_id}.md"
            budget.written += 1
        elif kind == "normalization" and known:
            open_folds[fold] = inbox_dir / f"{item_id}.md"

    budget.refreshed += decay_refreshed
    budget.deferred |= {e for e in turned_away if e not in open_decay}
    return {"written": written, "merged": merged, "skipped_multi_valued": skipped_multi,
            "skipped_confirmed_folds": skipped_confirmed, "skipped_bookkeeping": skipped_bookkeeping}


def _write_graph_edges(memory_path: Path, new_edges: list[dict]) -> None:
    """Add Sleep's new edges (Stage 2's relationships, Stage 4's ``draws on``, 5.5's ``mentions``, 5.55's media
    ``about``) to graph_edges.yaml. Every edge already in the file stays exactly as it is, every field and in order —
    a claim-backed row's ``claim_id``, ``observer``, ``context``, ``valid_from`` included (Stage 5.7 owns those rows).
    A new edge is added as ``{source, target, label}`` unless a bare edge (one with no ``claim_id``) of the same
    source, target and label (case aside) is already there, or an earlier new edge was. Before 2026-10-14 this
    rewrote the whole file as bare triples deduped by (source, target, label), so every Sleep write stripped the claim
    rows (5.7 put them back) and left a bare copy of each behind for good."""
    edges_file = memory_path / "graph_edges.yaml"

    data: dict = {}
    if edges_file.exists():
        try:
            data = markdown_parser.load_yaml_file(edges_file) or {}
        except Exception:
            # Unreadable: never overwritten with the new edges alone (that would drop every edge it holds).
            logger.warning("graph_edges.yaml is unreadable; new edges not written")
            return
        if not isinstance(data, dict):
            logger.warning("graph_edges.yaml is not a mapping; new edges not written")
            return
    existing_edges = list(data.get("edges") or [])

    def key(edge: dict) -> tuple[str, str, str]:
        return (edge.get("source", ""), edge.get("target", ""), str(edge.get("label", "") or "").lower())

    seen = {key(e) for e in existing_edges if isinstance(e, dict) and not e.get("claim_id")}
    added: list[dict] = []
    for edge in new_edges:
        if key(edge) in seen:
            continue
        seen.add(key(edge))
        added.append({
            "source": edge.get("source", ""),
            "target": edge.get("target", ""),
            "label": edge.get("label", "related to"),
        })
    if not added and edges_file.exists():
        return
    data["edges"] = existing_edges + added
    markdown_parser.write_yaml(edges_file, data)


def _update_related_fields(entities_dir: Path, relationships: list[dict]) -> None:
    """Update each entity's `related` frontmatter field based on new relationships."""
    # Build map of entity_id -> set of related IDs
    related_map: dict[str, set[str]] = {}
    for rel in relationships:
        src = rel.get("source", "")
        tgt = rel.get("target", "")
        if src and tgt:
            related_map.setdefault(src, set()).add(tgt)
            related_map.setdefault(tgt, set()).add(src)

    for entity_id, related_ids in related_map.items():
        filepath = entities_dir / f"{entity_id}.md"
        if not filepath.exists():
            continue
        parsed = markdown_parser.parse(filepath)
        existing_related = set(parsed.frontmatter.get("related", []) or [])
        updated = sorted(existing_related | related_ids)
        parsed.frontmatter["related"] = updated
        markdown_parser.write(filepath, parsed.frontmatter, parsed.body)


def carry_in(memory_path: Path, questions: list[tuple[dict, str]]) -> list[str]:
    """Another home's open questions (a reviewed bring-in, ruling 109), ``(frontmatter, body)`` with the ids they name
    already re-pointed, each under the next number here. One already open about the same page is left out. The paths,
    for their commit. Every file here is read once: this runs while the bank's doors are closed."""
    inbox_dir = Path(memory_path) / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)

    def key(fm: dict) -> tuple:
        return tuple(str(fm.get(k) or "") for k in ("kind", "entity_id", "predicate", "merge_target_hint", "claim_id",
                                                    "question", "title"))

    asked: set[tuple] = set()
    for path in inbox_dir.glob("inbox-*.md"):
        try:
            asked.add(key(markdown_parser.parse(path, ledger=False).frontmatter or {}))
        except Exception:  # noqa: BLE001 - an unreadable file is not this question
            continue
    n, paths = _next_inbox_num(inbox_dir), []
    for frontmatter, body in questions:
        if key(frontmatter) in asked:
            continue
        asked.add(key(frontmatter))
        while (inbox_dir / f"inbox-{n:03d}.md").exists():
            n += 1
        markdown_parser.write_new(inbox_dir / f"inbox-{n:03d}.md", frontmatter, body)
        paths.append(f"inbox/inbox-{n:03d}.md")
    return paths


def _next_inbox_num(inbox_dir: Path) -> int:
    """Next inbox number = max existing number + 1 (never count-based); the ONE allocator (``inbox_service.next_inbox_num``
    and ``inbox_migration`` are this function). A settled question (``inbox/settled/``, kept so its undo can return it
    under its number) and a closed decision (``inbox/decided/``, whose answer is read back by its id) keep theirs."""
    max_num = 0
    for filepath in [*inbox_dir.glob("inbox-*.md"), *(inbox_dir / "settled").glob("inbox-*.md"),
                     *(inbox_dir / "decided").glob("inbox-*.md")]:
        try:
            max_num = max(max_num, int(filepath.stem.split("-")[-1]))
        except ValueError:
            continue
    return max_num + 1
