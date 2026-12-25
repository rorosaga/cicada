"""Unified inbox service — one read path + one kind-dispatched resolver.

Replaces the split ``nudges`` / ``clarifications`` plumbing. All pending items
live as ``memory/inbox/inbox-NNN.md`` with a ``kind`` discriminator; this module
loads them into ``InboxItem`` and resolves them by routing on ``kind``.
"""

from __future__ import annotations

import contextvars
import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError

from api.config import Settings
from api.models.schemas import InboxCause, InboxCheck, InboxCheckFinding, InboxItem, InboxOption, InboxResolveRequest
from api.services import (
    alias_policy,
    bank_index,
    decay_policy,
    entity_types,
    fact_sources,
    inbox_actor,
    inbox_context,
    inbox_questions,
    inbox_review,
    inbox_shape,
    markdown_parser,
    pair_evidence,
    phone_numbers,
    predicates,
    question_origin,
    quiet_pages,
    same_name_pick,
    search_index,
    source_check,
    telemetry,
    which_one_file,
)
from api.services import private_store
from api.services.fresh_flight import FreshFlight
from api.services.id_utils import resolve_entity_file, sanitize_id
from api.services.inbox_generator import _next_inbox_num as fold_next_inbox_num
from api.services.inbox_generator import fold_claims
from api.services.sleep_refusal import SleepWriting
from api.services import sensitive_titles

logger = logging.getLogger(__name__)

#: G209 (2026-10-27, #483's merge day): an unflagged "Possible duplicate" question raised on or after this date may be
#: about a mention Sleep held whose id is the id of a DIFFERENT page — #483 began holding such names before Stage 2
#: marked its questions (`held_mention`, #484). Once the name's pending line is gone (Stage 2 joined it elsewhere), nothing
#: tells the two apart, so Sleep's "same" settle never folds the page of such a question unless it carries `fold_page`.
#: An older page-pair question keeps ruling 29's fold. ISO date, compared as a string.
UNFLAGGED_FOLD_CUTOFF = "2026-10-27"


# ---------- Loading ----------


def _inbox_dir(memory_path: Path) -> Path:
    return memory_path / "inbox"


def next_inbox_num(inbox_dir: Path) -> int:
    """Next inbox number: the one allocator, `inbox_generator._next_inbox_num` (a settled or decided question keeps its number)."""
    return fold_next_inbox_num(inbox_dir)


def _decision_wire(item_id: str, fm: dict) -> dict | None:
    from api.services import decisions

    try:
        return decisions.wire(item_id, fm)
    except Exception as exc:  # noqa: BLE001 — a derived field never costs the card
        logger.warning(f"decision wire skipped for {item_id}: {type(exc).__name__}")
        return None


def _required_input_for(kind: str) -> str:
    if kind in ("decay", "conflict", "divergence", "normalization", "removal", "followup", "page_edit", "sensitive",
                "chat_follow"):
        return "choice"
    if kind == "merge_suggestion":
        return "merge"
    return "freetext"


def _item_from_file(
    filepath: Path, *, today: str | None = None, context: "inbox_context.InboxContext | None" = None,
    order: "question_order.Tables | None" = None, scores: dict[str, float] | None = None,
    families: dict[str, str | None] | None = None,
) -> InboxItem:
    """One inbox file → ``InboxItem``.

    ``context`` (G115 Phase 1, R2) is the per-``load_inbox`` read cache; with it
    the item also carries what the OLD read path threw away at the API boundary
    (G97): the subject's type, the cause (conversation + excerpt), the
    extractor's confidence/model behind the item, and the G98 ``informational``
    flag for a conflict on a multi-valued predicate. Without it — every legacy
    caller and test — the shape is exactly what it was.
    """
    entry = None
    if context is not None and filepath.parent == context.memory_path / "inbox":
        # The item's header through `bank_index` (mtime-gated, speed 2026-10-29): a load after one answer re-parses the
        # one file that moved, not all 423. A malformed file is `None` here and parsed below, which raises as before.
        entry = bank_index.file(context.memory_path, "inbox", filepath.name)
    if entry is not None:
        fm, item_body = dict(entry.frontmatter), entry.body()
    else:
        parsed = markdown_parser.parse(filepath)
        fm, item_body = parsed.frontmatter, parsed.body
    kind = str(fm.get("kind", "decay"))
    if kind == "normalization" and context is not None:
        # Served on a live covered page when its opener is archived or gone — a
        # read-time projection; the file keeps its opener (G98/G115).
        anchor = _fold_anchor(context.memory_path, fm)
        if anchor != str(fm.get("entity_id", "") or ""):
            page = context.entity(anchor)
            name = str((page.frontmatter.get("name") if page is not None else None) or anchor)
            claim = next((c for e, c in fold_claims(fm) if e == anchor), None)
            fm = {**fm, "entity_id": anchor, "entity_name": name, "claim_id": claim,
                  "title": f"Confirm a predicate fold for {name}"}
    required_input = inbox_shape.required_input(fm, _required_input_for(kind))
    now = today or str(date.today())
    entity_id = str(fm.get("entity_id", "") or "")
    raw_options = inbox_questions.normalize_options(fm.get("options"))
    question = _opt_str(fm.get("question"))
    # Conflicts and clarifications always accept a free-text answer and a
    # deferral on the resolve path, so legacy items (written before G60,
    # no allow_* keys) must not lock the user into the closed option set.
    allow_other = bool(fm.get("allow_other", kind in ("conflict", "clarification")))
    allow_defer = bool(fm.get("allow_defer", kind in ("conflict", "clarification", "divergence")))

    hint = _opt_str(fm.get("hint"))
    extra: dict = {}
    followup_human: bool | None = None
    if context is not None:
        # G61 phase 2 S0: a conflict's hint is derived from the subject's
        # CURRENT sources, voiced by whoever added them (fact_sources.served_hint).
        page = context.entity(entity_id)
        hint = fact_sources.served_hint(fm, page.frontmatter.get("sources") if page is not None else None)
        if kind == "followup":
            # G141 PJ-6: served as a question at read, like decay — the file
            # holds only which claim to ask about. A claim that is gone raises,
            # so `load_inbox` skips the card with a logged warning and the next
            # proposer run removes the file.
            synthesised, followup_human = followup_synthesis(fm, context.claims(entity_id), now)
            question = synthesised["question"]
            raw_options = inbox_questions.normalize_options(synthesised["options"])
            allow_other, allow_defer = synthesised["allow_other"], synthesised["allow_defer"]
        if not raw_options and same_name_pick.applies(fm):
            # G227 (owner 2026-10-29): a mention said as a title pages share is asked which page it is — one option
            # per candidate plus "Another one", served at read (the labels carry derived qualifiers).
            def _lookup(pid: str) -> dict | None:
                found = context.entity(pid)
                return dict(found.frontmatter or {}) if found is not None else None

            picks = same_name_pick.options(context.memory_path, fm, _lookup)
            if picks:
                raw_options = picks
                question = question or same_name_pick.question(fm, len(picks) - 1, picks)
        if kind == "decay" and not raw_options:
            # G115 R5: decay is SERVED as a question object and never written as
            # one — the age phrase is computed from the subject page's live
            # `last_referenced`, so a stored copy could only go stale.
            synthesised = inbox_questions.decay_question(
                str(fm.get("entity_name", "") or entity_id),
                context.entity_last_referenced(entity_id),
                now,
            )
            question = synthesised["question"]
            raw_options = inbox_questions.normalize_options(synthesised["options"])
            allow_other, allow_defer = synthesised["allow_other"], synthesised["allow_defer"]
        # G115 R6: Sleep's own proposal is served FIRST so the card's initial
        # highlight (and `1`) lands on it. The file on disk keeps its order —
        # this is a read-time projection, like `age_days` and `cause`.
        # A decay question keeps its fixed order (Keep, then Archive — owner 2026-10-19): one key never means
        # opposite things in the Inbox's card and the quick review; the marker still names Sleep's proposal.
        rec = recommended_key(kind, fm, raw_options)
        if kind != "decay":
            raw_options = [o for o in raw_options if str(o.get("key")) == rec] + [
                o for o in raw_options if str(o.get("key")) != rec
            ]
        extra["recommended_key"] = rec
        extra["entity_type"] = context.entity_type(entity_id)
        extra["cause"] = InboxCause(**context.cause_for(fm, raw_options).to_wire())
        extra["informational"] = (
            kind == "conflict"
            # A "still?" question (`still_questions`) asks about ONE value, whatever the predicate's cardinality.
            and str(fm.get("asks") or "") != "still"
            # One read of the predicate map per inbox load (the context's vocabulary memoises per predicate): asking
            # `predicates.cardinality` per card deep-copied the map 117 times a load.
            and context.check_vocab().cardinality(str(fm.get("predicate", "") or "")) == "multi"
        )
        extra.update(_extractor_refs(fm, kind, context))
        # The quick review (owner 2026-10-19): what the page is and how often it was said, and a fold in words —
        # derived at read, never stored; a failure costs the field, never the card.
        if kind in inbox_review.SUBJECT_KINDS:
            try:
                extra["subject"] = inbox_review.subject_for(entity_id, context)
                if kind == "normalization":
                    extra["fold"] = inbox_review.fold_for({**fm, "entity_id": entity_id}, context)
                if kind == "merge_suggestion" and fm.get("merge_target_hint"):
                    extra["other_subject"] = inbox_review.subject_for(str(fm["merge_target_hint"]), context)
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"review context skipped for {filepath.name}: {type(exc).__name__}")
        # G61 phase 2 S2: which rung could answer this, derived at read and
        # never stored (source_check). Read-only — nothing acts on it yet. A
        # failure degrades to no `check`, never to a hidden card: load_inbox
        # skips any item whose read raises (plan R-AC40; G115 — a card is
        # never hidden for a derived field). Type only: a message could carry a ref.
        try:
            extra["check"] = InboxCheck(**source_check.for_item(fm, raw_options, context).to_wire())
        except Exception as exc:  # noqa: BLE001 — a derived field never costs the card
            logger.warning(f"checkability skipped for {filepath.name}: {type(exc).__name__}")
        # G227: a page whose title another page shares is named with its qualifier.
        try:
            extra.update(_same_name_fields(fm, entity_id, context))
        except Exception as exc:  # noqa: BLE001 — a derived field never costs the card
            logger.warning(f"same-name fields skipped for {filepath.name}: {type(exc).__name__}")
        # Vision item 10 / ruling 48 (1): the plain question and its reason, from the pages this context already read.
        try:
            extra.update(_spoken(fm, kind, question, entity_id, context, now))
        except Exception as exc:  # noqa: BLE001 — a derived field never costs the card
            logger.warning(f"wording skipped for {filepath.name}: {type(exc).__name__}")

    # The options as a person reads them (`inbox_wording.present_options`): dated by when each value was said, the
    # check's bookkeeping words dropped. The verdicts and the recommended key above were judged on the stored ones.
    shown = raw_options
    if context is not None and kind in ("conflict", "page_edit"):
        try:
            from api.services import inbox_wording

            shown = inbox_wording.present_options(
                {**fm, "options": raw_options}, now, claims=context.claims(entity_id),
                page_name=_page_namer(context), untimed=context.untimed())
        except Exception as exc:  # noqa: BLE001 — a derived field never costs the card
            logger.warning(f"option wording skipped for {filepath.name}: {type(exc).__name__}")
    options: list[InboxOption] = []
    for raw in shown:
        observed = _opt_str(raw.get("observed_at"))
        last_ref = _opt_str(raw.get("last_referenced")) or observed
        options.append(
            InboxOption(
                key=str(raw.get("key", "")),
                label=str(raw.get("label", "")),
                description=_opt_str(raw.get("description")),
                claim_id=_opt_str(raw.get("claim_id")),
                page_id=_opt_str(raw.get("page_id")),
                page_name=_opt_str(raw.get("page_name")),
                qualifier=_opt_str(raw.get("qualifier")),
                observed_at=observed,
                last_referenced=last_ref,
                age_days=inbox_questions.age_days(last_ref, now),
                # Both derived at read (G115 R6). Without a `context` the item
                # keeps its pre-G115 shape: no marker, no wire verdict.
                recommended=(context is not None and str(raw.get("key")) == extra.get("recommended_key")),
                verdict=(
                    None if context is None
                    else _followup_verdict(str(raw.get("key", "")), bool(followup_human))
                    if kind == "followup"
                    else _option_verdict(kind, str(raw.get("key", "")), fm, raw_options)
                ),
            )
        )

    if order is not None and scores is not None:
        # The order's score, from the PROJECTED frontmatter (a normalization item is served on its live page) and the
        # derived `informational`; kept beside the item, never on the wire (`question_order`). It never raises.
        scores[filepath.stem] = order.score(fm, informational=bool(extra.get("informational")))
        if families is not None:
            from api.services import question_order

            families[filepath.stem] = question_order.family(fm, informational=bool(extra.get("informational")))
    findings = _check_findings(fm)
    title = str(fm.get("title", "") or fm.get("entity_name", "") or "")
    if kind == "conflict":
        # One wording on every door: no predicate slug in a conflict's title, question or body (the app reads the
        # spoken question; the CLI and agents read these).
        from api.services import inbox_wording

        spoken_q = extra.get("spoken_question")
        title = inbox_wording.without_slug(title, spoken_q)
        # A question the file never stored stays None (``without_slug`` answers "" for nothing): the wire says "no question".
        question = inbox_wording.without_slug(question, spoken_q) if question is not None else None
        item_body = inbox_wording.without_slug(item_body)
    elif kind == "clarification" and not (item_body or "").strip():
        item_body = _came_up_in(extra.get("cause"), now)
    chat_follow_words = None
    if kind == "chat_follow":
        from api.services import chat_follow

        # G251: the short words, served whatever an older file stored; the chat's service says which logo to draw.
        chat_follow_words = chat_follow.served_words(fm)
        if chat_follow_words is not None:
            title, question, _details, words = chat_follow_words
            item_body = f"{question}\n\n{_details}"
            options = [InboxOption(key=o["key"], label=o["label"]) for o in words]
    return InboxItem(
        checks=findings, last_checked_at=findings[0].at if findings else None,
        chat_source=_opt_str(fm.get("source")) if kind == "chat_follow" else None,
        details=chat_follow_words[2] if chat_follow_words else None,
        yes_label=chat_follow.yes_label(str(fm.get("source"))) if chat_follow_words else None,
        id=filepath.stem,
        kind=kind,
        required_input=required_input,
        status=str(fm.get("status", "pending") or "pending"),
        priority=float(fm.get("priority", 0.0) or 0.0),
        entity_id=entity_id,
        entity_name=str(fm.get("entity_name", "") or ""),
        title=title,
        body=item_body,
        options=options,
        created_date=str(fm.get("created_date", "") or ""),
        question=question,
        allow_other=allow_other,
        allow_defer=allow_defer,
        predicate=_opt_str(fm.get("predicate")),
        hint=hint,
        channel=_opt_str(fm.get("channel")),
        remind_after=_opt_str(fm.get("remind_after")),
        updated_date=_opt_str(fm.get("updated_date")),
        uncertainty_type=fm.get("uncertainty_type"),
        suggested_classification=fm.get("suggested_classification"),
        suggested_confidence=fm.get("suggested_confidence"),
        merge_target_hint=fm.get("merge_target_hint"),
        asks=_opt_str(fm.get("asks")),
        sensitive_rows=([r for r in fm.get("rows") if isinstance(r, dict) and r.get("id") and r.get("episode")]
                        if kind == "sensitive" and isinstance(fm.get("rows"), list) else None),
        replaced=(int(fm["replaced"]) if kind == "sensitive" and isinstance(fm.get("replaced"), int) else None),
        rows=([r for r in fm.get("rows") if isinstance(r, dict) and r.get("id") and r.get("page") and r.get("ref")]
              if str(fm.get("asks") or "") == "sources" and isinstance(fm.get("rows"), list) else None),
        review=bool(fm.get("review")) if str(fm.get("asks") or "") == "sources" else False,
        source_episode=_opt_str(fm.get("source_episode")),
        source_episode_timestamp=_opt_str(fm.get("source_episode_timestamp")),
        claim_id=_opt_str(fm.get("claim_id")),
        asked_by=question_origin.wire(fm, kind),
        decision=_decision_wire(filepath.stem, fm) if kind == "decision" else None,
        scope_episodes=(which_one_file.scope_of(fm) or None) if kind == "merge_suggestion" else None,
        **extra,
    )


def _came_up_in(cause, today: str) -> str:
    """Where a name came up, for a clarification that stored no body: the conversation's title and age, and the line
    when the name was found in it (``inbox_context.cause_line`` — the one phrasing every door uses). Derived at
    read from the record; nothing is stored."""
    from api.services import inbox_context

    wire = cause.model_dump() if hasattr(cause, "model_dump") else dict(cause or {})
    if wire.get("tier", "none") == "none":
        return ""
    if not wire.get("mention_offsets"):
        wire["excerpt"] = ""   # the name was not found in the text: a quote of something else would mislead
    return "Came up in: " + inbox_context.cause_line(wire, today)


#: Kinds Cicada asks in plain words (`inbox_wording`); the rest (a removal, a page edit, an agent's request…) are the
#: person's own housekeeping and keep their stored words.
_SPOKEN_KINDS = frozenset({"conflict", "decay", "clarification", "merge_suggestion", "followup", "page_edit", "divergence",
                           "normalization"})


def _page_namer(context: "inbox_context.InboxContext"):
    """``id -> the page's name`` (None when there is no such page), for a label that is a page's id."""
    def name_of(pid: str) -> str | None:
        found = context.entity(str(pid or "")) if pid else None
        return str((found.frontmatter or {}).get("name") or "") or None if found is not None else None

    return name_of


def _spoken(fm: dict, kind: str, question: str | None, entity_id: str,
            context: "inbox_context.InboxContext", today: str) -> dict:
    """``{spoken_question, spoken_reason}`` for one served item, or ``{}``. The pages come from ``context``'s cache,
    so a warm read parses nothing new; the owner's id is read once per context."""
    from api.services import inbox_wording

    if kind not in _SPOKEN_KINDS or str(fm.get("asks") or "") == "sources":
        return {}

    def page(pid) -> dict | None:
        found = context.entity(str(pid or "")) if pid else None
        return dict(found.frontmatter) if found is not None else None

    from api.services import same_name

    owner_id = context.owner_id()
    conflict = kind == "conflict"
    said = inbox_wording.spoken({**fm, "question": question or fm.get("question")}, today,
                                page_fm=page(entity_id), other_fm=page(fm.get("merge_target_hint")),
                                owner_id=owner_id, same=same_name.qualifiers(context.memory_path),
                                titled=_titled_pages(fm, context),
                                claims=context.claims(entity_id) if conflict else None,
                                page_name=_page_namer(context) if conflict else None,
                                owner_name=(page(owner_id) or {}).get("name") if owner_id else None,
                                untimed=context.untimed() if conflict else frozenset(),
                                where=_where_it_came_up(fm, context))
    return {"spoken_question": said.question or None, "spoken_reason": said.reason or None}


def _where_it_came_up(fm: dict, context: "inbox_context.InboxContext") -> str | None:
    """The title of the conversation a question was raised from (ruling 83), read from the record at read; None when it has
    none. A name's question says where the name came up."""
    if str(fm.get("kind") or "") != "clarification":
        return None
    episode = context.episode(str(fm.get("source_episode") or "") or None)
    efm = (episode.frontmatter if episode is not None else {}) or {}
    title = sensitive_titles.title_shown(str(efm.get("title") or "").strip(), efm)
    return title or None


def _page_lookup(context: "inbox_context.InboxContext"):
    """`same_name_pick`'s lookup over the request's own page cache."""
    def lookup(pid: str) -> dict | None:
        page = context.entity(pid)
        return (page.frontmatter or {}) if page is not None else None

    return lookup


def _same_name_fields(fm: dict, entity_id: str, context: "inbox_context.InboxContext") -> dict:
    """G227: ``entity_display_name`` / ``merge_target_display_name`` when that page's title is shared, and
    ``same_title`` — the pages a question about a shared name names (stored by Stage 2, only ids still on disk)."""
    from api.services import same_name

    same = same_name.qualifiers(context.memory_path)
    out: dict = {}
    if not same:
        # Ruling 83: a question about a mention that could be several pages (a nickname, a short name) names them whether
        # or not any two share a title.
        titled = same_name_pick.offered(fm, _page_lookup(context))
        if titled and str(fm.get("kind") or "") == "merge_suggestion":
            out["same_title"] = titled
        return out

    def named(pid) -> str | None:
        q = same.get(str(pid or ""))
        if not q:
            return None
        page = context.entity(str(pid))
        name = str(((page.frontmatter if page is not None else {}) or {}).get("name") or pid)
        return same_name.display(name, q)

    # A duplicate question's entity is the mention, whose id may be spelled like a page's: never named as that page.
    if str(fm.get("kind") or "") != "merge_suggestion" and (shown := named(entity_id)):
        out["entity_display_name"] = shown
    if shown := named(fm.get("merge_target_hint")):
        out["merge_target_display_name"] = shown
    titled = same_name_pick.offered(fm, _page_lookup(context))
    if len(titled) >= 1 and str(fm.get("kind") or "") == "merge_suggestion":
        out["same_title"] = titled
    return out


def _titled_pages(fm: dict, context: "inbox_context.InboxContext") -> list[dict]:
    """The pages a question about a shared name names (``same_title``), each ``{id, name, qualifier}`` — for the
    wording layer, which reads no file."""
    from api.services import same_name

    out = []
    for pid in same_name_pick.offered(fm, _page_lookup(context)):
        page = context.entity(pid)
        if page is None:
            continue
        fmp = page.frontmatter or {}
        out.append({"id": pid, "name": str(fmp.get("name") or pid), "type": str(fmp.get("type") or ""),
                    "qualifier": same_name.qualifier(context.memory_path, pid), "roles": fmp.get("owner_roles")})
    return out


def _check_findings(fm: dict) -> list[InboxCheckFinding]:
    """The item's ``checks:`` list as served (G61 S3): newest first, a malformed row skipped, never a hidden card."""
    out: list[InboxCheckFinding] = []
    for row in fm.get("checks") or []:
        if not isinstance(row, dict) or not row.get("at") or not row.get("outcome"):
            continue
        out.append(InboxCheckFinding(
            at=str(row["at"]), checker=str(row.get("checker") or "agent"),
            checker_kind=str(row.get("checker_kind") or "agent"), host=str(row.get("host") or ""),
            ref=_opt_str(row.get("ref")),
            outcome=str(row["outcome"]), option_key=_opt_str(row.get("option_key")),
            proposed_value=_opt_str(row.get("proposed_value")), quote=_opt_str(row.get("quote"))))
    return sorted(out, key=lambda f: f.at, reverse=True)


def _extractor_refs(fm: dict, kind: str, context: "inbox_context.InboxContext") -> dict:
    """The extractor's side of the item, for the card's provenance line.

    Mirrors what ``_feedback_refs`` records at resolve time (G113) so the app
    can show ``Cicada's guess at 0.42`` BEFORE the person answers: decay →
    the item's priority (the decayed confidence), clarification/merge → the
    extractor's ``suggested_confidence``, conflict → the proposed claim's
    ``confidence`` and ``authored_by``. Read-only; ids and numbers only.
    """
    from api.services import git_service

    out: dict = {"extractor_confidence": None, "extractor_model": None}
    if kind == "decay":
        out["extractor_confidence"] = _as_float(fm.get("priority"))
    elif kind == "merge_suggestion":
        # Owner 2026-11-04 (`pair_evidence`): a guess about the pair, below ruling 29's act threshold — a question
        # raised before this carried the matched mention's extraction confidence (0.9 on "Is <h> the same as you?").
        value = _as_float(fm.get("suggested_confidence"))
        out["extractor_confidence"] = None if value is None else min(value, pair_evidence.MAX_GUESS)
    elif kind == "clarification":
        out["extractor_confidence"] = _as_float(fm.get("suggested_confidence"))
    else:
        claim_id = _opt_str(fm.get("claim_id"))
        if claim_id:
            claim = next((c for c in context.claims(str(fm.get("entity_id", "") or "")) if c.id == claim_id), None)
            if claim is not None:
                out["extractor_confidence"] = _as_float(claim.confidence)
                out["extractor_model"] = _opt_str(
                    git_service.canonical_author(claim.authored_by) if claim.authored_by else None)
    return out


def _opt_str(value: object) -> str | None:
    """Normalize an optional YAML scalar to ``str`` (YAML may parse dates)."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _subject_gone(memory_path: Path, entity_id: str, kind: str) -> bool:
    """G98: True when ``entity_id`` no longer names a live entity.

    The decay engine can archive (or a merge/manual edit can drop) the very
    entity an inbox item is still asking about — the item then becomes
    structurally unanswerable and must not be served. An unparseable page is
    NOT treated as gone (fail open — a read error must not silently hide a
    live question).

    **A missing page is kind-aware (Devin PR #24 round 1, finding 1).** For
    ``conflict`` and ``merge_suggestion`` a missing subject genuinely means
    the question is dead — those kinds are only ever generated FROM an
    existing page. A ``clarification``, though, can legitimately be about an
    entity that has no page yet: answering it is what CREATES the page (see
    ``clarification_manager`` — the subject is minted with no existence
    check). Gating a missing-page clarification would remove the user's only
    manual path to promote it, so a missing page is NOT "gone" for that kind
    — only an explicit ``archived``/``dropped`` status is, same as every
    other kind, since that is a real "we gave up on this" signal regardless
    of whether the item is asking a question or reporting a conflict.
    """
    if not entity_id:
        return False
    filepath = resolve_entity_file(memory_path, entity_id)
    if filepath is None:
        if kind == "merge_suggestion":
            # G209: Stage 2 asks "is <name> the same as <page>?" about a name it parked below the promotion bar —
            # no page yet, still in memory. Gone only once its pending line is too.
            from api.services import pending_store

            return sanitize_id(entity_id) not in pending_store.waiting_ids(memory_path)
        return kind != "clarification"
    # The page's header through `bank_index` (mtime-gated): a warm process re-parses no page that did not move
    # (inbox lag, 2026-10-17). A malformed or vanished page is `None` — fail open, as a parse error always was.
    page = bank_index.file(memory_path, "entities", filepath.name)
    if page is None:
        return False
    fm = page.frontmatter
    if kind == _NAME_QUESTION:
        # "What's the name of your partner?" is about who the person is, not whether the page stays live: a faded
        # page is still asked about (it may be the most important person in the owner's life). Only a dropped page
        # retires it; a page merged away is missing and retires it above.
        return str(fm.get("status", "active") or "active") == "dropped"
    return str(fm.get("status", "active") or "active") in ("archived", "dropped")


#: The served kind :func:`_hidden` is asked with for a clarification that asks for a name (``asks: name``).
_NAME_QUESTION = "clarification:name"


def _hiding_kind(kind: str, asks: object) -> str:
    return _NAME_QUESTION if kind == "clarification" and str(asks or "") == "name" else kind


def _hidden(
    memory_path: Path, *, kind: str, entity_id: str, remind_after: str | None,
    today: str, include_deferred: bool = False,
) -> bool:
    """The one rule for a parsed item that is on disk but not served.

    :func:`load_inbox` and :func:`served_counts` both ask it, so the menu bar's
    count can never again include cards the inbox will not show (49 counted
    against 35 listed on 2026-10-06: 14 items whose subject was archived,
    dropped or gone).
    """
    if not include_deferred and remind_after and inbox_questions.is_deferred(
        {"remind_after": remind_after}, today
    ):
        return True
    return _subject_gone(memory_path, entity_id, kind) or _subject_quiet(memory_path, entity_id)


def _subject_quiet(memory_path: Path, entity_id: str) -> bool:
    """Owner ruling 2026-10-20: a quiet page — one only an import made, not yet mentioned (`quiet_pages`) — is never
    asked about. Derived at read, so the question is held on disk, unserved, and comes back the day the person's
    first mention lights the page; nothing is deleted. A subject with no page is never quiet."""
    if not entity_id:
        return False
    filepath = resolve_entity_file(memory_path, entity_id)
    if filepath is None:
        return False
    # G246: a list of saved posts has a page of its own and is never asked about (it is never quiet, so this is its own
    # exclusion: a question is held, unserved, for any page that is one).
    from api.services import list_pages

    entry = bank_index.file(Path(memory_path), "entities", filepath.name)
    if entry is not None and list_pages.is_list(entry.frontmatter):
        return True
    # G246: a saved post the person gave a reason to is an ordinary page (`page_is_dimmed`): it may be asked about; a post
    # drawn as a row never is.
    return quiet_pages.page_is_dimmed(memory_path, filepath.stem)


def _fold_anchor(memory_path: Path, fm: dict) -> str:
    """The page a predicate-fold question is served on (G98/G115 review round 1).

    One question covers a pair across pages (``covered_claims``), so it is not
    tied to the page that happened to open it: the first covered page that is
    still live answers for it, and the opener only when none is — then the
    usual subject rule hides it. Every other kind keeps its ``entity_id``."""
    entity_id = str(fm.get("entity_id", "") or "")
    if str(fm.get("kind", "") or "") != "normalization":
        return entity_id
    for eid, _cid in fold_claims(fm):
        if not _subject_gone(memory_path, eid, "normalization"):
            return eid
    return entity_id


def served_counts(memory_path: Path) -> tuple[int, dict[str, int]]:
    """How many items :func:`load_inbox` serves, in total and by kind.

    Reads frontmatter through ``bank_index`` (cached, mtime-gated) instead of
    building every item. A file with no ``kind`` falls back to
    :func:`load_inbox` itself rather than guessing ``_item_from_file``'s
    ``"decay"`` default; a malformed file is absent from both paths.
    """
    today = str(date.today())
    # Speed 2026-10-29: when the built list is current (Home and the Inbox read it), the count IS that list's — no
    # second walk of every item's subject. Otherwise the header walk below, remembered on the same inputs as the
    # built list's (what it reads is what `load_inbox` reads) plus the agent requests'.
    from api.services import agent_requests, group_sort, group_suggest

    with bank_index.shared_scans():
        built = _built_if_current(memory_path, today)
        key = None if built is not None else (_built_inputs(memory_path, today), agent_requests.mtime(memory_path),
                                              group_suggest.stamp(memory_path), group_sort.stamp(memory_path))
    if built is not None:
        items = top_items(memory_path) + built
        return len(items), dict(Counter(i.kind.value for i in items))
    with _BUILT_LOCK:
        hit = _COUNTS.get(str(memory_path))
    if hit is not None and hit[0] == key:
        return hit[1][0], dict(hit[1][1])
    out = _served_counts_walk(memory_path, today)
    with _BUILT_LOCK:
        _COUNTS[str(memory_path)] = (key, (out[0], dict(out[1])))
    return out


#: bank -> (the walk's inputs, (total, by kind)) for :func:`served_counts` (speed 2026-10-29).
_COUNTS: dict[str, tuple[tuple, tuple[int, dict[str, int]]]] = {}


def _served_counts_walk(memory_path: Path, today: str) -> tuple[int, dict[str, int]]:
    requests = len(agent_request_items(memory_path))
    suggested = len(group_suggestion_items(memory_path))
    asked = len(group_question_items(memory_path))
    total = requests + suggested + asked
    by_kind: Counter = Counter({"agent_request": requests} if requests else {})
    if suggested:
        by_kind["group_suggestion"] = suggested
    if asked:
        by_kind["group_question"] = asked
    for f in bank_index.files(memory_path, "inbox"):
        if not f.stem.startswith("inbox-"):
            continue
        fm = f.frontmatter
        if "kind" not in fm:
            items = top_items(memory_path) + load_inbox(memory_path)
            return len(items), dict(Counter(i.kind.value for i in items))
        kind = str(fm["kind"])
        if kind not in inbox_shape.kinds():
            continue    # `load_inbox` cannot show it: counted apart (`unreadable`)
        if _hidden(
            memory_path, kind=_hiding_kind(kind, fm.get("asks")), entity_id=_fold_anchor(memory_path, fm),
            remind_after=_opt_str(fm.get("remind_after")), today=today,
        ):
            continue
        total += 1
        by_kind[kind] += 1
    return total, dict(by_kind)


def agent_request_items(memory_path: Path) -> list[InboxItem]:
    """G205: the open agent requests (``agent_requests``, outside the bank) as inbox items, newest first. Never in a
    demo bank: a real request must not show in the demo's screenshots."""
    from api.services import agent_requests, demo_guard

    if demo_guard.is_demo(memory_path):
        return []
    rows = sorted(agent_requests.open_requests(memory_path), key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return [InboxItem(**agent_requests.as_inbox_item(r)) for r in rows]


def group_suggestion_items(memory_path: Path) -> list[InboxItem]:
    """G260 S6: the one card while Sleep's suggested groups wait (`group_suggest`, outside the bank). Never in a demo bank."""
    from api.services import demo_guard, group_suggest

    if demo_guard.is_demo(memory_path):
        return []
    item = group_suggest.as_inbox_item(memory_path)
    return [InboxItem(**item)] if item else []


def group_question_items(memory_path: Path) -> list[InboxItem]:
    """G260 S7: Sleep's one question about a new group while it waits (`group_sort`, outside the bank). Never in a demo bank."""
    from api.services import demo_guard, group_sort

    if demo_guard.is_demo(memory_path):
        return []
    item = group_sort.as_inbox_item(memory_path)
    return [InboxItem(**item)] if item else []


def top_items(memory_path: Path) -> list[InboxItem]:
    """The cards served above the questions that are not files of the bank: an agent's requests, then Sleep's groups,
    then its one question about a new group (at most one of each of the last two, never both)."""
    return agent_request_items(memory_path) + group_suggestion_items(memory_path) + group_question_items(memory_path)


def load_inbox(memory_path: Path, *, include_deferred: bool = False) -> list[InboxItem]:
    """Load inbox items, sorted: pending first, then the expected change in what gets read (``question_order``), date desc.

    Deferred items (``remind_after`` still in the future, §2.3-4) are hidden by
    default — the file stays on disk and the card returns on its own the day the
    date passes. ``include_deferred=True`` is for maintenance callers.

    Two defensive filters (G98) apply regardless of ``include_deferred``, and
    filter at read only — nothing is deleted on disk:
    - an item that cannot be read is left out, counted (:func:`unreadable`, which the
      Inbox shows) and logged once per version of the file, naming it (previously a bare
      ``except: continue`` made it invisible forever, e.g. ``inbox-3747.md``'s unquoted
      colon in ``uncertainty_type``);
    - an item whose subject is ``archived``/``dropped`` is skipped for every
      kind; an item whose ``entity_id`` resolves to no file at all is skipped
      for ``conflict``/``merge_suggestion``/``decay`` (only ever generated
      FROM an existing page) but kept for ``clarification`` — its subject can
      legitimately not have a page yet, and answering it is what creates one
      (see :func:`_subject_gone`).

    G115 Phase 1: every item served carries its ``cause`` (G97, three tiers,
    ``[ no source recorded ]`` when none), ``entity_type``, and — for a conflict
    on a predicate the vocabulary marks multi-valued — ``informational: true``
    (G98). All three are derived at read from one shared
    :class:`inbox_context.InboxContext`, never stored.
    """
    slot = (str(memory_path), include_deferred)

    def read() -> list[InboxItem]:
        today = str(date.today())
        # One listing per directory for the whole read (and for the route's ETag around it): the inputs key, the
        # context's indices and `page_use` see the same scan.
        with bank_index.shared_scans():
            key = _built_inputs(memory_path, today)
            with _BUILT_LOCK:
                hit = _BUILT.get(slot)
            if hit is not None and hit[0] == key:
                return hit[1]
            with search_index.one_reader(memory_path):
                items = _build_inbox(memory_path, today=today, include_deferred=include_deferred)
        with _BUILT_LOCK:
            _BUILT[slot] = (key, items)
        return items

    # Speed 2026-12-04: readers that arrive together share one read (`fresh_flight`): four state refreshes and the
    # app's `GET /inbox` used to rebuild the same 800 cards side by side after every captured turn.
    return list(_READS.run(slot, read)[0])


#: One inbox read per (bank, include_deferred) at a time, shared by every caller that arrived before it started.
_READS: FreshFlight = FreshFlight()


#: Speed 2026-10-29: the built list per (bank, include_deferred), with the inputs it was built from. ``GET /inbox`` at
#: the owner's scale (423 questions) rebuilt every card on every read — about 0.5 s of CPU — though nothing it reads
#: had moved. A hit is the same list a rebuild would make; any input moving rebuilds. Process-local and disposable.
#: Callers read the items and never edit them (each gets its own list).
_BUILT: dict[tuple[str, bool], tuple[tuple, list[InboxItem]]] = {}
_BUILT_LOCK = threading.Lock()


def _built_inputs(memory_path: Path, today: str) -> tuple:
    """Everything :func:`_build_inbox` reads, as stamps: the day (deferral, ages), the inbox, every page and its claims
    ledger, every episode (subjects, causes, claims, quiet pages, page use — fingerprints of name, size and nanosecond
    mtime, the ETag's own), and the files beside them (``inbox_inputs.side_stamps``: the predicate map, the held names,
    the owner's id). The seed vocabulary ships with the code."""
    from api.services import graph_builder, inbox_inputs, question_order

    mp = Path(memory_path)
    return (
        today,
        # The day-cut read counts (today's reads count from tomorrow, so this moves at most with the day).
        question_order.stamp(mp, today=date.fromisoformat(today)),
        graph_builder.inbox_stamp(mp),
        bank_index.dir_fingerprint(mp / "entities"),
        bank_index.ledger_fingerprint(mp / "entities"),
        bank_index.dir_fingerprint(private_store.folder(mp)),
        inbox_inputs.side_stamps(mp),
    )


def _built_if_current(memory_path: Path, today: str) -> list[InboxItem] | None:
    """The built list (deferred items hidden) when every input it was built from is unchanged, else ``None``."""
    with _BUILT_LOCK:
        hit = _BUILT.get((str(memory_path), False))
    if hit is None or hit[0] != _built_inputs(memory_path, today):
        return None
    return list(hit[1])


def reset_built() -> None:
    """Forget every built list and remembered count (tests)."""
    with _BUILT_LOCK:
        _BUILT.clear()
        _COUNTS.clear()
    _READS.forget()


def _build_inbox(memory_path: Path, *, today: str, include_deferred: bool) -> list[InboxItem]:
    inbox_dir = _inbox_dir(memory_path)
    # G115 R2: one read cache for the whole inbox — episode + entity frontmatter
    # through bank_index, claim blocks parsed once per subject.
    context = inbox_context.InboxContext(memory_path, today=today)
    from api.services import question_order

    order = question_order.tables(memory_path, today=date.fromisoformat(today), prune=True)
    scores: dict[str, float] = {}
    families: dict[str, str | None] = {}
    items: list[InboxItem] = []
    unread: list[dict] = []
    for filepath in sorted(inbox_dir.glob("inbox-*.md")):
        try:
            item = _item_from_file(filepath, today=today, context=context, order=order, scores=scores, families=families)
        except FileNotFoundError:
            continue    # answered or closed since the listing
        except Exception as exc:
            unread.append({"id": filepath.stem, "reason": _cannot_read(filepath, exc)})
            continue
        if item.kind.value == "decision" and item.decision and item.decision.get("state") != "open":
            continue    # past its expiry: the hourly `decisions.tend` moves it out
        if _hidden(
            memory_path, kind=_hiding_kind(item.kind.value, item.asks), entity_id=item.entity_id,
            remind_after=item.remind_after, today=today, include_deferred=include_deferred,
        ):
            continue
        items.append(item)
    with _BUILT_LOCK:
        _UNREAD[str(memory_path)] = unread
    # Pending first, then the expected change in what gets read (`question_order`, ruling 70), then newest; a tie
    # keeps the file order (ids ascend), as the stable sort does.
    # Owner 2026-12-01: an agent's open decision sits above every other question (an agent waits on it, and it ends),
    # the soonest to end first.
    items.sort(
        key=lambda i: (
            0 if i.status == "pending" else 1,
            (0, (i.decision or {}).get("expiresAt") or "") if i.kind.value == "decision" else (1, ""),
            -scores.get(i.id, i.priority),
            _neg_date_key(i.created_date),
        )
    )
    # Never a wall of one type (`question_order.spaced`); a resolved item keeps its place behind the open ones.
    open_count = sum(1 for i in items if i.status == "pending")
    first = sum(1 for i in items[:open_count] if i.kind.value == "decision")
    items[first:open_count] = question_order.spaced(items[first:open_count],
                                                    lambda i: families.get(i.id, i.kind.value))
    try:
        _mark_chains(memory_path, items, context)
    except Exception as exc:  # noqa: BLE001 — a derived field never costs the inbox
        logger.warning(f"same-person chains skipped: {type(exc).__name__}")
    return items


#: bank -> the open questions its last build could not read: ``{id, reason}``, never a word of them.
_UNREAD: dict[str, list[dict]] = {}
#: (file, its stamp) already said in the log: a broken file is one line, not one per read (4,000 in a morning, 2026-12-11).
_UNREAD_SAID: set[tuple] = set()


def _cannot_read(filepath: Path, exc: Exception) -> str:
    """Why a question cannot be shown: ``value:<field>`` for a value the inbox does not know, else ``format``. Logged once
    per version of the file, by its name and the field: what it says stays out of the log."""
    reason = "format"
    if isinstance(exc, ValidationError):
        fields = sorted({str(e["loc"][0]) for e in exc.errors() if e.get("loc")})
        reason = "value:" + ",".join(fields)
    try:
        st = filepath.stat()
        said = (str(filepath), st.st_mtime_ns, st.st_size)
    except OSError:
        said = (str(filepath),)
    if said not in _UNREAD_SAID:
        _UNREAD_SAID.add(said)
        logger.warning(f"inbox question {filepath.name} can't be shown ({reason}, {type(exc).__name__})")
    return reason


def unreadable(memory_path: Path) -> list[dict]:
    """The open questions the inbox holds and cannot show, ``[{id, reason}]``: what :func:`load_inbox` left out, counted
    where the person sees it (``GET /inbox/unreadable``) instead of only in a log."""
    load_inbox(memory_path)
    with _BUILT_LOCK:
        return [dict(row) for row in _UNREAD.get(str(memory_path), [])]


def _mark_chains(memory_path: Path, items: list[InboxItem], context) -> None:
    """#501's read-time grouping, served to the app: open duplicate questions about people that chain into one person
    (three names or more) each carry the chain, its one question and the pairs' names. Nothing is joined here."""
    from api.services import inbox_catchup, inbox_wording

    rows = [(i.id, {"kind": i.kind.value, "entity_id": i.entity_id, "merge_target_hint": i.merge_target_hint,
                    "suggested_classification": i.suggested_classification})
            for i in items if i.kind.value == "merge_suggestion" and i.status == "pending"]
    if len(rows) < 2:
        return
    by_id = {i.id: i for i in items}
    order = {i.id: n for n, i in enumerate(items)}

    def said(pid: str | None, fallback: str) -> str:
        page = context.entity(pid) if pid else None
        fm = dict(page.frontmatter) if page is not None else {}
        return inbox_wording.speakable(fm.get("name") or fallback or pid or "", fm)

    for ids in inbox_catchup.groups(memory_path, rows):
        members = sorted(ids, key=lambda x: order[x])
        pairs, names = [], []
        for mid in members:
            it = by_id[mid]
            a = said(it.entity_id, it.entity_name)
            b = said(it.merge_target_hint, it.merge_target_hint or "")
            pairs.append({"id": mid, "a": a, "b": b})
            for n in (a, b):
                if n and n not in names:
                    names.append(n)
        lead = by_id[members[0]]
        said_group = inbox_wording.spoken({"kind": "merge_suggestion", "entity_id": lead.entity_id},
                                          context.today, page_fm={"type": "person"}, group=names)
        for mid in members:
            it = by_id[mid]
            it.chain, it.chain_pairs = members, pairs
            it.chain_question, it.chain_reason = said_group.question, said_group.reason


def _neg_date_key(created_date: str) -> str:
    """Invert a YYYY-MM-DD string so ascending sort yields descending dates."""
    inverted = []
    for ch in created_date:
        if ch.isdigit():
            inverted.append(str(9 - int(ch)))
        else:
            inverted.append(ch)
    return "".join(inverted)


# ---------- Date helpers (mirrors conflict_resolver / clarifications) ----------


def _extract_date(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
        return text[:10]
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def _max_date(*candidates: str | None) -> str | None:
    values = [c for c in candidates if c]
    return max(values) if values else None


# ---------- Git move/remove helpers (merge-direction renames) ----------


async def _git_move(memory_path: Path, src: Path, dst: Path) -> None:
    """Rename ``src`` -> ``dst`` via ``git mv`` so history follows the file.

    Falls back to a filesystem rename when git refuses (e.g. the file is
    untracked). The trailing ``commit_resolution`` runs ``git add -A`` either
    way, so the move is captured in the commit regardless of path taken.
    """
    from api.services import git_service, settle_guard

    settle_guard.writing(src)   # inside a Sleep settle: both paths as they are now are their pictures (`settle_guard`)
    settle_guard.writing(dst)
    try:
        await git_service._run_git(
            memory_path, "mv", "-f", str(src), str(dst)
        )
    except Exception:
        if src.exists():
            src.replace(dst)
    settle_guard.renamed(src, dst)   # and what it left: ``src`` gone, ``dst`` holding the moved bytes
    from api.services import claims_ledger, page_ledgers

    if claims_ledger.is_page(src):   # a page's ledgers move with it; the commit names the page and takes them
        for ledger, target in zip(page_ledgers.paths(src), page_ledgers.paths(dst)):
            if ledger.exists():
                await _git_move(memory_path, ledger, target)


async def _git_remove(memory_path: Path, target: Path) -> None:
    """Remove ``target`` via ``git rm`` (filesystem fallback when untracked)."""
    from api.services import git_service, settle_guard

    settle_guard.writing(target)
    try:
        await git_service._run_git(memory_path, "rm", "-f", str(target))
    except Exception:
        if target.exists():
            target.unlink()
    settle_guard.wrote(target, None)   # what it left: the path gone


def _merge_manifest(paths: list[str], *, removed: str) -> list[str]:
    """One manifest line per file a merge answer wrote or removed (audit
    2026-10-05 P1-3: the resolution commits exactly its manifest's files)."""
    trigger = "inbox/merge_suggestion/resolved:merge"
    lines = []
    for rel in dict.fromkeys(paths):
        verb = "removed (merged)" if rel == removed else "updated"
        lines.append(f"{rel}: {verb} (trigger: {trigger})")
    return lines


# ---------- Resolution dispatch ----------


# Option keys that carry their own meaning rather than pointing at one option:
# "both" keeps every competing claim open, "neither" closes them all.
_SPECIAL_KEYS = {"both", "neither"}
#: The rows of a question that are not values anyone said.
_NOT_A_VALUE = _SPECIAL_KEYS | {"other", "remind_later"}


def _action_label(kind: str, request: InboxResolveRequest, options: list[dict]) -> str:
    """Name the action a resolution took, for the commit trigger and the ledger.

    G113: an inbox resolution is the user's verdict on the extractor's belief —
    the grounded reward the Era-of-Experience framing says the system should
    learn from. Recording only that the item was resolved threw that verdict
    away; the label (``archive``, ``pick:1``, ``neither``, ``reject`` …) is what
    lets a later reader tell agreement from overrule. Pure. ``options`` is the
    item's normalized option list (``{"key": ...}`` dicts) so a picked key can be
    checked against the special ``both``/``neither`` keys.
    """
    action = (request.action or "").strip().lower()
    key = (request.option_key or "").strip()
    if kind == "decay":
        return action or "answer"
    if kind == "followup":
        if action == "skip":
            return "skip"
        if key:
            return key
        return "answer" if (request.answer or "").strip() else (action or "answer")
    if kind in ("removal", "sensitive"):
        if action == "skip":
            return "skip"
        if key in ("keep", "remove"):
            return key
        return action or "answer"
    if kind == "chat_follow":
        return "skip" if action == "skip" else (key or action or "answer")
    if kind == "decision":
        return "skip" if action == "skip" else (f"pick:{key}" if key else "answer")
    if kind == "page_edit":
        # G198: the person applies an agent's proposed edit or leaves the page as it is.
        if action in ("skip", "dismiss"):
            return action
        return key if key in ("apply", "dismiss") else (action or "answer")
    if kind in ("conflict", "divergence", "normalization"):
        if action == "dismiss":
            return "dismiss"
        if action == "skip":
            return "skip"
        if key:
            return key if key in _SPECIAL_KEYS else f"pick:{key}"
        if request.answer:
            return "answer"
        return action or "answer"
    # clarification / merge_suggestion
    if kind == "merge_suggestion" and key:
        # G227: a same-title question's picked page is a merge, "Another one" a reject (`same_name_pick`).
        if key.startswith(same_name_pick.PAGE_PREFIX):
            return "merge"
        if same_name_pick.is_another(key):
            return "reject"
    if key == "rather_not_say":
        return "rather_not_say"
    if action in ("answer", "resolve"):
        return "answer"
    if action in ("dismiss", "merge", "reject", "skip"):
        return action
    return action or "answer"


# ---------- Feedback ledger (G113 slice 2) ----------

_NEUTRAL_LABELS = ("defer", "skip", "remind_later")


def _verdict(
    kind: str,
    label: str,
    option_key: str | None,
    item_claim_id: str | None,
    options: list[dict],
) -> str:
    """R3: did the user agree with what the extractor proposed?

    Returns ``agreed`` / ``overruled`` / ``neutral``. The table is fixed HERE, at
    emit time, and the result is written into the ledger as a string — a later
    reader must never re-derive it, because the per-kind rules will drift as
    kinds gain actions and a re-derivation would silently re-grade history.

    A conflict ``pick`` is graded against the item's ``claim_id`` (the NEW claim
    Sleep proposed): picking it is agreement, picking anything else is an
    overrule. An entity-path conflict (Stage 3's prose comparison, none raised since G98)
    proposes no claim at all — ``claim_id`` is absent and every option carries
    ``claim_id: None`` — so a pick there grades ``neutral``: there is no
    extractor belief to agree or disagree with, and calling it an overrule would
    skew the feedback ratio against a model that never took a side.
    """
    if label in _NEUTRAL_LABELS:
        return "neutral"
    # R3: the proposal came from the browser's own diff, never from the
    # extractor — there is no model belief to agree or disagree with, the
    # same reasoning already used for an entity-path conflict with no
    # `claim_id` just below.
    if kind == "removal":
        return "neutral"
    if kind == "decay":
        return {"archive": "agreed", "keep_active": "overruled"}.get(label, "neutral")
    if kind == "conflict":
        if label == "both":
            return "neutral"
        if label.startswith("pick:"):
            if item_claim_id is None:
                return "neutral"
            picked = next((o for o in options if str(o.get("key")) == str(option_key)), None)
            return (
                "agreed"
                if picked is not None and _opt_str(picked.get("claim_id")) == item_claim_id
                else "overruled"
            )
        return "overruled"  # neither / free-text answer / dismiss
    if kind == "divergence":
        return {"1": "agreed", "0": "overruled"}.get(str(option_key), "neutral")
    if kind == "normalization":
        return {"0": "agreed", "1": "overruled"}.get(str(option_key), "neutral")
    if kind == "clarification":
        return {"answer": "agreed", "merge": "agreed", "dismiss": "overruled"}.get(label, "neutral")
    if kind == "merge_suggestion":
        return {"merge": "agreed", "reject": "overruled"}.get(label, "neutral")
    if kind == "page_edit":
        # G198: the agent's proposal, graded by the person — the reward signal for an edit (G113).
        return {"apply": "agreed", "dismiss": "overruled"}.get(label, "neutral")
    return "neutral"


def _followup_verdict(label: str, human: bool) -> str:
    """R-PJB24: grade the extractor or agent that said "ongoing" — never the
    person. On a thread Sleep or an agent wrote, Done and Still going agree
    with it and "That didn't happen" overrules it; Stopped, Missed, Dropped, a
    move or free text say nothing about whether the claim was right. On the
    person's own thread, or a G17 `due` (a date, not a belief), every answer
    is neutral — there is no model to grade."""
    if human or label in _NEUTRAL_LABELS:
        return "neutral"
    return {"done": "agreed", "still": "agreed", "didnt": "overruled"}.get(label, "neutral")


def _followup_claim(claims: list, claim_id: str):
    """The follow-up's claim — its open copy first (a withdrawn event keeps
    its id on the closed half), else any claim with that id, else None."""
    same = [c for c in claims if c.id == claim_id]
    return next((c for c in same if c.valid_to is None), same[0] if same else None)


def followup_human(claim) -> bool:
    """Whose words the follow-up asks about, for R-PJB24's grade."""
    from api.services.claim_reconciler import is_human

    return is_human(claim) or claim.predicate == "due"


def followup_synthesis(fm: dict, claims: list, today: str, *, verbatim_ok: bool = True) -> tuple[dict, bool]:
    """`(question object, the claim is the person's)` for a `followup` item —
    one synthesis for `GET /inbox` and both MCP readers, so the agent and the
    app are shown the same card (G115 R9). Raises `LookupError` when the claim
    is gone. `verbatim_ok` is the caller's `raw_excerpts` (R-PJ23)."""
    claim_id = str(fm.get("claim_id") or "")
    claim = _followup_claim(claims, claim_id) if claim_id else None
    if claim is None:
        raise LookupError(f"follow-up claim {claim_id!r} is gone")
    predicate = str(fm.get("predicate") or claim.predicate or "")
    name = str(fm.get("entity_name") or fm.get("entity_id") or "")
    if predicate == "due":
        from api.services.project_timeline import _due_name   # lazy: a wide import graph

        name = _due_name(claim, name)
    return (inbox_questions.followup_question(predicate, claim, name=name, today=today, verbatim_ok=verbatim_ok),
            followup_human(claim))


# G115 R5 — the keys `QuestionView` sends for a decay item, mapped onto the
# legacy verbs so the G113 R1 trigger labels stay byte-identical.
_DECAY_KEY_TO_ACTION = {"archive": "archive", "keep": "keep_active", "keep_active": "keep_active"}


def _normalize_decay_request(kind: str, request: InboxResolveRequest) -> InboxResolveRequest:
    """`resolve` + `option_key` on a decay item → the legacy verb (R5).

    Every question-carrying kind is answered with one verb (``resolve``) and a
    key; decay's resolver predates that and switches on ``keep_active``/
    ``archive``. Translating here — before :func:`_action_label` — keeps
    :func:`_resolve_decay` and the G113 R1 commit labels untouched. An unknown
    key is a client bug: 400, nothing written, exactly as
    :func:`_resolve_conflict` treats a typo'd key.

    **Free text on a decay item is refused the same way** (final review H1).
    ``decay_question`` sets ``allow_other: False`` — there is no free-text
    answer a decay item can honour — but until this guard an ``answer`` without
    a recognised key fell through to :func:`_resolve_decay`'s ``else`` branch,
    which appended the prose to the entity body, left the page ``decaying`` at
    its decayed confidence and deleted the item: a "yes, still relevant"
    silently inverted into an archive-shaped outcome. Refusing is the only
    honest answer — the caller should send ``keep``/``archive``, or ``defer``.
    """
    if kind != "decay" or (request.action or "").strip().lower() not in ("resolve", "answer"):
        return request
    key = (request.option_key or "").strip().lower()
    if not key:
        if (request.answer or "").strip():
            raise HTTPException(
                400,
                "A decay item takes no free-text answer (allow_other is false): "
                f"send optionKey one of {sorted(inbox_questions.DECAY_OPTION_KEYS)}, "
                "or action 'defer'.",
            )
        return request
    if key not in _DECAY_KEY_TO_ACTION:
        raise HTTPException(
            400,
            f"Unknown optionKey {key!r} for a decay item. Expected one of "
            f"{sorted(inbox_questions.DECAY_OPTION_KEYS)}.",
        )
    return request.model_copy(update={"action": _DECAY_KEY_TO_ACTION[key]})


def _normalize_pick_request(kind: str, fm: dict, request: InboxResolveRequest, memory_path) -> InboxResolveRequest:
    """G227 (owner 2026-10-29): ``resolve`` + a same-title question's key → the inbox's own verb, before
    :func:`_action_label`. ``page:<id>`` merges the mention into that page (``merge_target`` = the id, the page
    surviving); ``none`` is a ``reject`` the clarification resolver applies to every candidate. A key that is not one
    of this question's — a page dropped or merged away since it was served — is a 400, nothing written."""
    if (kind != "merge_suggestion" or (request.action or "").strip().lower() not in ("resolve", "answer")
            or not (request.option_key or "").strip() or not same_name_pick.applies(fm)):
        return request
    verb = same_name_pick.picked(fm, request.option_key, same_name_pick.bank_lookup(memory_path))
    if verb is None:
        raise HTTPException(400, f"Unknown optionKey {request.option_key!r} for this question: pick one of the pages "
                                 f"it lists, or {same_name_pick.ANOTHER_KEY!r}.")
    if verb[0] == "merge":
        return request.model_copy(update={"action": "merge", "merge_target": verb[1], "merge_survivor": None})
    return request.model_copy(update={"action": "reject"})


def _option_verdict(kind: str, key: str, fm: dict, options: list[dict]) -> str:
    """What picking ``key`` would be graded as — the same table the ledger
    writes, evaluated once at read so wire == ledger (G115 §4).

    Never raises. :func:`_normalize_decay_request` 400s on a decay key it does
    not know, which is right on the WRITE path and fatal on the read one: a
    legacy decay item carrying flat options (keys ``"0"``/``"1"``) would raise
    inside :func:`_item_from_file`, and ``load_inbox``'s broad ``except`` would
    then log a warning and drop the card from the inbox entirely. An ungradeable
    key is ``neutral`` here and stays answerable.
    """
    try:
        request = _normalize_decay_request(kind, InboxResolveRequest(action="resolve", option_key=key))
    except HTTPException:
        return "neutral"
    label = _action_label(kind, request, options)
    return _verdict(kind, label, key, _opt_str(fm.get("claim_id")), options)


def recommended_key(kind: str, fm: dict, options: list[dict]) -> str | None:
    """The ONE option Sleep proposed (G115 R6) — the key :func:`_verdict` grades
    ``agreed`` — or ``None``.

    Never ``neither``/``both`` (G121: a stale-escalated question marks Sleep's
    own claim or nothing), never on a ``merge_suggestion`` (G115 §4 — no initial
    highlight on a merge) and never on a ``clarification`` (it proposes nothing;
    every answer grades ``agreed``, so a marker would be freshness dressed as a
    proposal). An entity-path conflict has no item ``claim_id``, grades every
    pick ``neutral``, and therefore carries no recommendation — a large share of
    live conflicts (G98), stated rather than papered over. Nor on ``removal`` —
    Sleep proposed nothing here; the browser did (R3).

    **A decay item's options are synthesised here when the caller has none**
    (final review H2). R5 serves decay's question at READ time and never writes
    it to the file, so the two call sites disagreed: ``_item_from_file`` passes
    the synthesised options and gets ``archive``, while :func:`_emit_resolution`
    reads the item's on-disk frontmatter — which has no ``options:`` at all —
    and recorded ``recommended_key: null`` / ``picked_recommended: false`` for
    the most common inbox kind, even though the card, the MCP blurb and the wire
    all showed ``archive (Recommended)``. Synthesising the same two options here
    makes the ledger's R8 signal agree with what the person was actually shown.
    The name and date are irrelevant to the verdict table (only the KEYS are),
    so the cheap placeholder question is enough.
    """
    if kind == "decision":
        # Owner 2026-12-01: the asking agent's own recommendation, stored with the question (`decisions`).
        rec = str(fm.get("recommended_key") or "")
        return rec if any(str(o.get("key")) == rec for o in options) else None
    if kind in ("merge_suggestion", "clarification", "removal", "followup", "page_edit"):
        # G141 PJ-6: a follow-up proposes nothing — it asks how it went. G198: Cicada proposed no edit; an agent did.
        return None
    if fm.get("trigger") == "sleep/phone_number":
        return None    # ruling 55: it asks because the person's line did not say; Sleep has no proposal
    if kind == "decay" and not options:
        options = inbox_questions.normalize_options(
            inbox_questions.decay_question("", None, str(date.today()))["options"]
        )
    agreed = [
        str(o.get("key")) for o in options
        if str(o.get("key") or "") not in _SPECIAL_KEYS and str(o.get("key") or "")
        # A legacy decay item with flat options ("0"/"1") is not the synthesised
        # question and has no proposal to mark — `_option_verdict` grades those
        # `neutral`, so they simply never reach `agreed`.
        and _option_verdict(kind, str(o.get("key")), fm, options) == "agreed"
    ]
    return agreed[0] if len(agreed) == 1 else None


def _owner_observer(settings, memory_path=None) -> str:
    """The observer id for a claim the OWNER states from the inbox.

    G117: delegates to `owner_identity.resolve_observer` — the ONE
    resolution every observer-literal site in the codebase now shares (see
    that module's docstring). `memory_path` is optional only because two
    legacy call sites here don't thread it yet; passing it enables R1's
    migration-safety rung (rung 3).
    """
    from api.services import owner_identity

    return owner_identity.resolve_observer(memory_path, settings)


def _item_age_days(fm: dict, today: date) -> int | None:
    raw = fm.get("created_date")
    if raw in (None, ""):
        return None
    try:
        created = raw if isinstance(raw, date) else date.fromisoformat(str(raw)[:10])
    except (TypeError, ValueError):
        return None
    return max(0, (today - created).days)


def _as_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _feedback_refs(fm: dict, kind: str, label: str, request: InboxResolveRequest, memory_path: Path) -> dict:
    """Which claim won, which lost, and how sure the extractor was — BEFORE the
    resolver touches anything.

    Must run before the kind branch: ``_resolve_conflict`` bumps the winner's
    confidence to 0.9 and unlinks the item file, so reading afterwards would
    record the post-resolution confidence as the extractor's and lose the item.
    A claims block that will not parse (or an entity page that is gone) simply
    yields no claim info — this is bookkeeping, never a reason to block a
    resolve. Only ids and numbers leave this function.
    """
    from api.services import git_service

    out: dict = {"winner": None, "losers": [], "extractor_confidence": None, "extractor_model": None}
    item_claim = _opt_str(fm.get("claim_id"))
    existing_claim = _opt_str(fm.get("existing_claim_id"))
    options = inbox_questions.normalize_options(fm.get("options") or [])
    option_ids = [str(o["claim_id"]) for o in options if o.get("claim_id")]
    key = (request.option_key or "").strip()
    lookup_id: str | None = item_claim

    if kind == "decay":
        out["extractor_confidence"] = _as_float(fm.get("priority"))
        return out
    if kind in ("clarification", "merge_suggestion"):
        out["extractor_confidence"] = _as_float(fm.get("suggested_confidence"))
        return out
    if kind == "conflict":
        if label.startswith("pick:"):
            picked = next((o for o in options if str(o.get("key")) == key), None)
            winner = _opt_str(picked.get("claim_id")) if picked else None
            out["winner"] = winner
            out["losers"] = [cid for cid in option_ids if cid != winner]
            lookup_id = winner or item_claim
        elif label in ("neither", "answer"):
            out["losers"] = list(option_ids)
        # both / dismiss / skip / defer: nothing closed, nothing reinforced.
    elif kind == "divergence":
        if key == "0":
            out["winner"], out["losers"] = existing_claim, [c for c in (item_claim,) if c]
        elif key == "1":
            out["winner"], out["losers"] = item_claim, [c for c in (existing_claim,) if c]
    elif kind == "normalization":
        out["winner"] = item_claim

    if lookup_id:
        try:
            from api.services.claims import parse_claims

            entity_path = resolve_entity_file(memory_path, str(fm.get("entity_id", "") or ""))
            if entity_path is not None:
                parsed = markdown_parser.parse(entity_path)
                claim = next((c for c in parse_claims(parsed.body) if c.id == lookup_id), None)
                if claim is not None:
                    out["extractor_confidence"] = _as_float(claim.confidence)
                    out["extractor_model"] = _opt_str(
                        git_service.canonical_author(claim.authored_by) if claim.authored_by else None)
        except Exception:  # noqa: BLE001 — no claim info is an acceptable answer
            logger.debug("feedback refs: claim lookup failed", exc_info=True)
    return out


def _use_bucket(settings, fm: dict) -> str | None:
    """``page_use``'s enum for the item's page, or None when it cannot be read (bookkeeping never blocks an answer)."""
    try:
        from api.services import page_use

        return page_use.bucket(page_use.item_use(page_use.scores(settings.memory_path), fm))
    except Exception:  # noqa: BLE001
        return None


def _impact_bucket(settings, fm: dict) -> str | None:
    """``question_order``'s enum (high|mid|low) for the question as it stood when the person answered, or None when it
    cannot be scored. Computed at admission - before the resolver writes - because a merge removes the page it
    scored (``_use_bucket`` below reads after the write and has that flaw; it is left as it was)."""
    try:
        from api.services import predicates, question_order

        informational = (str(fm.get("kind") or "") == "conflict" and str(fm.get("asks") or "") != "still"
                         and predicates.cardinality(settings.memory_path, str(fm.get("predicate") or "")) == "multi")
        order = question_order.tables(settings.memory_path)
        return question_order.bucket(order.score(fm, informational=informational))
    except Exception:  # noqa: BLE001 - bookkeeping never blocks an answer
        return None


def _emit_resolution(
    fm: dict,
    item_id: str,
    kind: str,
    request: InboxResolveRequest,
    label: str,
    settings,
    *,
    winner: str | None = None,
    losers=(),
    extractor_confidence: float | None = None,
    extractor_model: str | None = None,
    verdict_override: str | None = None,
    extra_refs: dict | None = None,
    impact: str | None = None,
) -> None:
    """Append one ``resolution`` ledger row. Ids/enums/numbers only. Never raises.

    G113: the user's answer is a grounded reward from the environment (Era of
    Experience §3) — the one signal that says whether the extractor's belief
    was right. The entity page keeps the *edit*; this row keeps the *verdict*,
    in the machine-global ledger where `GET /consumption/feedback` can rate a
    model on it without ever opening a bank. No claim text, no label, no
    answer string: the ledger lives outside the bank and must stay safe to
    read anywhere.
    """
    try:
        options = inbox_questions.normalize_options(fm.get("options") or [])
        rec = recommended_key(kind, fm, options)
        verdict = verdict_override or _verdict(kind, label, request.option_key, _opt_str(fm.get("claim_id")), options)
        telemetry.record(
            telemetry.UsageEvent(
                kind="resolution",
                stage="feedback",
                bank=telemetry.bank_name(settings),
                invocations=0,
                billing="free",
                refs={
                    "item_id": item_id,
                    "kind": kind,
                    "predicate": _opt_str(fm.get("predicate")),
                    "entity_id": _opt_str(fm.get("entity_id")),
                    "action": label,
                    "option_key": _opt_str(request.option_key),
                    "verdict": verdict,
                    "winner_claim_id": winner,
                    "loser_claim_ids": list(losers),
                    "extractor_confidence": extractor_confidence,
                    "extractor_model": extractor_model,
                    "item_age_days": _item_age_days(fm, date.today()),
                    # G115 R8: was Sleep's proposal the one picked? Key + bool
                    # only — the ledger never carries a label or an excerpt.
                    "recommended_key": rec,
                    "picked_recommended": bool(rec)
                    and (str(request.option_key or "").strip().lower() == rec or label == rec),
                    # Vision item 10 (G113): which question shape it was and how used its page is — enums only, so
                    # the reward can say whether the use-weighted order asks what the person answers.
                    "asks": _opt_str(fm.get("asks")),
                    "page_use": _use_bucket(settings, fm),
                    # Ruling 70: the question_order bucket (high|mid|low) at admission, so a later human reading of
                    # `GET /consumption/feedback` can check the order's constants. Nothing is auto-applied.
                    "impact": impact,
                    # G141 PJ-6 (R-PJB24): ids and enums only — never the sentence.
                    **(extra_refs or {}),
                    # Ruling 29: Sleep's settle is recorded as Sleep's (`by: sleep` + its rule), never the person's.
                    **inbox_actor.ledger_refs(),
                },
            )
        )
    except Exception:  # noqa: BLE001 — a ledger failure never blocks a user's answer
        logger.debug("resolution ledger write failed", exc_info=True)


#: G177/G183(a) — the answer every resolve door (``/inbox``, and the deprecated
#: ``/nudges`` and ``/clarifications``) gives while Sleep holds the pages.
SLEEP_BUSY = "Sleep is updating your memory. Try answering again in a moment."

#: An inbox id is a file's own name in ``inbox/`` (G198 review B1: "INBOX-003" opened ``inbox-003.md`` on a
#: case-insensitive disk, and a percent-encoded id named it too, past every guard keyed on the canonical id). Every
#: writer names items ``inbox-NNN``; older items and the deprecated nudge/clarification doors use other lowercase stems,
#: so the rule is the shape (lowercase letters, digits, ``-`` and ``_``; no dot, slash or ``%``) plus the exact name the
#: directory lists — a spelling that only resolves through the disk's case folding is refused.
_ITEM_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,127}")


def _check_item_id(item_id: str, memory_path: Path | None = None) -> None:
    if not isinstance(item_id, str) or not _ITEM_ID.fullmatch(item_id):
        raise HTTPException(400, "An inbox id looks like 'inbox-001'.")
    if memory_path is not None:
        inbox = _inbox_dir(memory_path)
        try:
            listed = f"{item_id}.md" in {p.name for p in inbox.iterdir()} if inbox.is_dir() else False
        except OSError:
            listed = False
        if not listed and (inbox / f"{item_id}.md").exists():
            raise HTTPException(400, "An inbox id is the item's own name, exactly as listed (e.g. 'inbox-001').")


#: What the agent relayed of the person's answer to the item being resolved, as ``[{episode, quote}]`` (owner, 2026-10-14):
#: set by :func:`_resolve_admitted` for the length of one answer, read by the resolvers that write or confirm a
#: claim, so the claim cites the person's words. A ContextVar, not an argument threaded through every resolver:
#: most kinds write no claim, and the ones that do read it in one line.
_ANSWER_QUOTE: "contextvars.ContextVar[list[dict] | None]" = contextvars.ContextVar("inbox_answer_quote", default=None)


def _quote_spans(memory_path: Path) -> list:
    """The evidence spans for the relayed answer (G118: located in its relay episode, so the span is the relaying
    agent's text, kind ``assistant``), or ``[]`` without one."""
    items = _ANSWER_QUOTE.get()
    if not items:
        return []
    from api.services import evidence as evidence_mod

    return evidence_mod.verify_many(memory_path, items)


#: What may name the relaying agent or its conversation in frontmatter and a git trailer: a short id, nothing else.
_RELAY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,79}$")
RELAY_SOURCE = "agent_relay"


def _relay_id(value) -> str | None:
    text = str(value or "").strip()
    return text if _RELAY_ID.match(text) else None


def _write_relay_episode(memory_path: Path, fm: dict, item_id: str, words: str, *, relayed_by: str,
                         session_id: str | None) -> str:
    """What the agent relayed of the person's answer to ``item_id``, kept as a small episode of its own — as the
    AGENT's text, never as the person's verbatim words (review B1, 2026-10-14). Nothing verifies that an agent's
    ``quote`` is what the person typed, so the turn is the relaying agent's (``assistant``: a span into it reads as
    the agent's words, not ``user``), and the episode says who relayed it and from which conversation
    (``relayed_by``, ``session_id``, ``harness``). ``source: agent_relay`` is untimed (``episode_time``): the
    conversation itself is captured on its own, so the relay never counts as a second conversation. Already
    processed: Sleep never re-reads it."""
    from datetime import timezone

    from api.services import episode_ids, episode_staging, when as when_mod

    name = str(fm.get("entity_name") or fm.get("entity_mention") or fm.get("entity_id") or item_id)
    now = datetime.now(timezone.utc)
    instant = when_mod.utc_z(now)
    extra = {"relayed_by": relayed_by, "harness": relayed_by, "inbox_item": item_id}
    if session_id:
        extra["session_id"] = session_id
    draft = episode_staging.EpisodeDraft(
        title=f"Answer on {name}, relayed by {relayed_by}", source_id=f"agent-relay:{instant}:{item_id}",
        timestamp=instant, original_date=episode_ids.id_day(now), source=RELAY_SOURCE, origin="inbox",
        turns=[episode_staging.Turn(text=words, speaker="assistant", ts=instant)], extra=extra,
        queue_for_sleep=False, writer="mcp")
    result = episode_staging.stage([draft], private_store.folder(Path(memory_path)), bank=Path(memory_path).name)
    return result.episode_ids[draft.source_id]


async def resolve(
    item_id: str, request: InboxResolveRequest, settings: Settings
) -> dict:
    """Resolve an inbox item by routing on its ``kind``. Returns a status dict.

    409 while Sleep holds the pages (``sleep_cycle.is_writing``, G177): an answer
    rewrites entity pages and the item itself, and one written between a batch's
    read and its commit would be lost or swept into that commit under the
    model's name. A defer too — the item file rides the same ``git add -A``.
    Between a drain's batches it goes through and commits alone. Asked once the
    bank's write admission is held (G183), and held through the answer's writes
    and its commit: a window cannot open in between."""
    from api.services import write_admission

    _check_item_id(item_id)
    # An early answer only (the admitted pass asks again): no model call is spent while Sleep holds the pages.
    if write_admission.probe():
        raise SleepWriting(SLEEP_BUSY)
    synthesis = await _conflict_synthesis(item_id, request, settings)   # the model call, outside admission
    # Phone parity slice 4: a phone's answer says so in the commit and the ledger row (the route stamped `via`).
    phone = inbox_actor.set_phone(request.device_id if (request.via or "") == "phone" else None)
    try:
        return await write_admission.run_admitted(
            settings.memory_path, lambda: _resolve_admitted(item_id, request, settings, synthesis),
            refuse=lambda: SleepWriting(SLEEP_BUSY))
    finally:
        inbox_actor.reset_phone(phone)


async def _resolve_admitted(item_id: str, request: InboxResolveRequest, settings: Settings,
                            synthesis: "_Synthesis | None" = None) -> dict:
    _check_item_id(item_id, settings.memory_path)
    path = _inbox_dir(settings.memory_path) / f"{item_id}.md"
    if not path.exists():
        raise HTTPException(404, f"Inbox item {item_id} not found")

    parsed = markdown_parser.parse(path)
    kind = str(parsed.frontmatter.get("kind", "decay"))
    if kind in ("sensitive", "chat_follow") and ((request.via or "").strip().lower() == "agent" or request.relayed_by
                                                  or request.quote):
        # G235: taking words out of a conversation, or leaving them, is the person's act alone. G251: so is letting
        # Cicada read someone else's messages.
        raise HTTPException(403, "This is the person's to answer, in the app.")
    if kind == "page_edit" and ((request.via or "").strip().lower() == "agent" or request.relayed_by or request.quote):
        # A relayed quote is an agent's account (G115): it never stands in for the person applying a proposal either.
        # G198 review B1: only the person applies or leaves a proposed edit — an agent's answer, its author's least
        # of all, would be committed as the person's acceptance.
        raise HTTPException(403, "A proposed page edit is the person's to apply or leave, in the app.")

    # G115 R5 — a decay item answered through `QuestionView` arrives as
    # `resolve` + `archive|keep`; translate it into the legacy verb here, before
    # `_action_label`, so the G113 R1 commit triggers stay byte-identical.
    request = _normalize_decay_request(kind, request)
    request = _normalize_pick_request(kind, parsed.frontmatter, request, settings.memory_path)
    # G141 PJ-6 (R-PJB3): a follow-up's "not now" is 30 days, whatever asked
    # for it — its explicit option, an MCP `defer`, or an older client's 7-day
    # button — so a quiet thread is never re-asked within the month.
    if kind == "followup" and ((request.action or "").strip().lower() in ("defer", "remind_later")
                               or (request.option_key or "").strip() == "remind_later"):
        days = max(inbox_questions.FOLLOWUP_DEFER_DAYS, int(request.remind_days or 0))
        return await _defer(path, parsed, request.model_copy(update={"remind_days": days}), settings, item_id,
                            label="remind_later")
    # G113 R6 (landed by G115 Phase 1): `remind_later` was a snooze nothing
    # read — it wrote `snooze_until`, left the item visible, and committed
    # "entity updated" for an entity it never touched. It is a 7-day defer.
    if kind == "decay" and (request.action or "").strip().lower() == "remind_later":
        return await _defer(
            path, parsed, request.model_copy(update={"remind_days": 7}), settings, item_id,
            label="remind_later",
        )

    # G60 §2.4 — `defer` is kind-agnostic: it never touches claims or the entity
    # page, it just pushes the item out of sight until `remind_after`.
    if request.action == "defer":
        return await _defer(path, parsed, request, settings, item_id)

    # G113 — name the action and read the extractor's side of it BEFORE the
    # branch: the resolvers rewrite claim confidences and unlink the item file.
    label = _action_label(
        kind, request, inbox_questions.normalize_options(parsed.frontmatter.get("options") or [])
    )
    feedback = {**_feedback_refs(parsed.frontmatter, kind, label, request, settings.memory_path),
                "impact": _impact_bucket(settings, parsed.frontmatter)}

    # Audit 2026-10-05 P1-3: what the uncommitted pages and items hold BEFORE the
    # answer writes, so an edit already on a page the answer rewrites is
    # committed apart from it, never as the person's.
    from api.services import git_service as _git_service

    before = await _git_service.snapshot_dirty(settings.memory_path)
    extra_lines: list[str] = []
    emit_extra: dict = {}
    committed = False   # a resolver that commits inside its own page-lock section says so
    # Owner, 2026-10-14: an answer the person gave in conversation carries what the agent relayed of it. It is kept
    # as a small relay episode (the agent's text, who relayed it, which conversation) and cited as the answer's
    # evidence; the commit names the relaying agent and the conversation. A normalization answer commits inside its
    # own lock section, so it never takes one (and it never reaches the conversation anyway).
    from api.services import demo_guard, inbox_ask_gate

    # Never into a demo bank (review B2): the person's real conversation must not leak into the demo's content.
    words = ("" if kind == "normalization" or demo_guard.is_demo(settings.memory_path)
             else inbox_ask_gate.clean_quote(request.quote))
    relayed_by = _relay_id(request.relayed_by) or "agent"
    session_id = _relay_id(request.session_id)
    quote_episode = (_write_relay_episode(settings.memory_path, parsed.frontmatter, item_id, words,
                                          relayed_by=relayed_by, session_id=session_id) if words else None)
    # Sleep's settle (ruling 29) sets the person's own located words before calling in; a request never does.
    token = _ANSWER_QUOTE.set([{"episode": quote_episode, "quote": words}] if quote_episode
                              else (_ANSWER_QUOTE.get() if inbox_actor.is_sleep() else None))
    try:
        entity_id, skipped, extra_lines, emit_extra, committed = await _route_resolution(
            kind, path, parsed, request, settings, item_id, label, synthesis, before)
    except BaseException:
        if quote_episode:
            private_store.unlink(private_store.path(settings.memory_path, quote_episode), missing_ok=True)
            bank_index.invalidate()
        raise
    finally:
        _ANSWER_QUOTE.reset(token)
    if kind == "conflict" and str(parsed.frontmatter.get("asks") or "") == "still" and not skipped:
        # A "still?" question answered is not asked again for a while (`still_questions`, the `_merge_rejected.yaml`
        # pattern): an enum and a day, committed with the answer.
        from api.services import still_questions

        if still_questions.record_answer(settings.memory_path, _opt_str(parsed.frontmatter.get("claim_id")) or "",
                                         still_questions.answer_enum(label), str(date.today())):
            extra_lines = [*extra_lines,
                           f"{still_questions.FILE}: updated (source: {item_id}, trigger: inbox/conflict/resolved)"]
    if quote_episode and skipped:
        private_store.unlink(private_store.path(settings.memory_path, quote_episode), missing_ok=True)
        bank_index.invalidate()
        quote_episode = None
    if quote_episode:
        extra_lines = [*extra_lines,
                       f"{private_store.rel(quote_episode)}: created (source: {item_id}, trigger: inbox/{kind}/resolved)"]
        emit_extra = {**emit_extra, "extra_refs": {**(emit_extra.get("extra_refs") or {}),
                                                   "answered_in": "conversation"}}

    # A skip is a neutral row, not a missing one — "asked, not answered" is
    # itself informative about the question.
    _emit_resolution(parsed.frontmatter, item_id, kind, request, label, settings, **feedback, **emit_extra)

    if skipped:
        return {"status": "skipped", "id": item_id}

    relay = {"relayed_by": relayed_by, "sessions": [session_id] if session_id else None} if quote_episode else {}
    return await _commit_answer(settings, item_id, kind, label, entity_id, extra_lines, committed, path, before,
                                quote_episode, relay)


async def _route_resolution(kind: str, path, parsed, request, settings, item_id: str, label: str, synthesis,
                            before=None):
    """The per-kind resolver, by ``kind``: ``(entity_id, skipped, extra_lines, emit_extra, committed)``."""
    extra_lines: list[str] = []
    emit_extra: dict = {}
    committed = False
    if kind == "decay":
        entity_id, skipped = await _resolve_decay(path, parsed, request, settings)
    elif kind == "removal":
        entity_id, skipped = await _resolve_removal(path, parsed, request, settings)
    elif kind == "conflict":
        entity_id, skipped, extra_lines = await _resolve_conflict(
            path, parsed, request, settings, synthesis
        )
    elif kind == "divergence":
        entity_id, skipped, extra_lines = await _resolve_divergence(
            path, parsed, request, settings, item_id
        )
    elif kind == "normalization":
        entity_id, skipped, extra_lines, committed = await _resolve_normalization(
            path, parsed, request, settings, item_id, label
        )
    elif kind == "clarification" and str(parsed.frontmatter.get("asks") or "") == "name":
        entity_id, skipped, extra_lines = await _resolve_name(path, parsed, request, settings)
    elif kind == "clarification" and str(parsed.frontmatter.get("asks") or "") == "speaker":
        entity_id, skipped, extra_lines = await _resolve_speaker(path, parsed, request, settings)
    elif kind == "clarification" and str(parsed.frontmatter.get("asks") or "") == "sources":
        entity_id, skipped, extra_lines = await _resolve_where_to_check(path, parsed, request, settings)
    elif kind in ("clarification", "merge_suggestion"):
        entity_id, skipped, extra_lines = await _resolve_clarification(
            path, parsed, request, settings
        )
    elif kind == "followup":
        entity_id, skipped, extra_lines, emit_extra = await _resolve_followup(
            path, parsed, request, settings, item_id, label
        )
    elif kind == "page_edit":
        entity_id, skipped, committed = await _resolve_page_edit(path, parsed, settings, label, before)
    elif kind == "sensitive":
        entity_id, skipped, committed = await _resolve_sensitive(path, parsed, request, settings, label, before)
    elif kind == "chat_follow":
        entity_id, skipped, committed = await _resolve_chat_follow(path, parsed, settings, label, before, request.answer)
    elif kind == "decision":
        entity_id, skipped, committed = await _resolve_decision(path, parsed, request, settings, label, before)
    else:
        raise HTTPException(400, f"Unknown kind {kind}")
    return entity_id, skipped, extra_lines, emit_extra, committed


async def _commit_answer(settings, item_id: str, kind: str, label: str, entity_id: str, extra_lines: list[str],
                         committed: bool, path, before, quote_episode: str | None, relay: dict | None = None) -> dict:
    """Commit one answer as the person's and refresh the state projection (the tail of :func:`resolve`)."""
    # Avoid the local import becoming a hard module-load dependency cycle.
    from api.services import git_service

    # G113 R1/R2 — the trigger names the action taken, and a decay verdict
    # states the resulting status so history classifies it as `statusChange`.
    # ``parsed`` was read before the branch unlinked the item file; never
    # re-read it here.
    change = "updated"
    if kind == "decay" and label == "archive":
        change = "status archived"
    elif kind == "decay" and label == "keep_active":
        change = "status active"
    elif kind == "removal" and label == "remove":
        change = "status archived"
    if not committed:
        await git_service.commit_resolution(
            settings.memory_path,
            entity_id,
            f"inbox/{kind}/resolved:{label}",
            extra_lines,
            change=change,
            # The item file the answer retired; the page and every manifest line's
            # file are read from the manifest itself — nothing else is committed.
            paths=[path.relative_to(settings.memory_path).as_posix()],
            before=before,
            **(relay or {}),
        )
    # G53 (R4) — the pending count just changed; refresh the projection
    # cheaply (repo blocks are the app's last look, never a git run) and commit it
    # alone as `cicada`. Best-effort: a projection failure never fails a
    # person's answer. Runs AFTER the commit on purpose: `commit_resolution`
    # used to be `git add -A` (audit P1-3 scoped it to the answer's own files),
    # and the projection is not the person's answer. It commits its own rewrite for the mirror
    # reason (final review, 2026-09-03): a rewrite left dirty was reproduced
    # riding in the NEXT resolution's `Cicada-Author: user` commit — the
    # G85-class smear R2/R3 exist to prevent — so `refresh_and_commit`, not
    # `refresh`, is the only regeneration entry point that touches disk.
    try:
        from api.services import state_dictionary

        if not inbox_actor.is_sleep():   # Sleep refreshes once, after its whole tending pass
            await state_dictionary.refresh_and_commit(settings.memory_path, settings)
    except Exception as exc:
        logger.warning(f"state refresh after resolution skipped: {type(exc).__name__}: {exc}")
    out = {"status": "resolved", "id": item_id}
    if quote_episode:
        out["quoteEpisode"] = quote_episode
    return out


async def _defer(path, parsed, request, settings, item_id: str, *, label: str = "defer") -> dict:
    """Push an item's ``remind_after`` into the future; the file stays.

    The rewritten item is committed here (scoped to the one inbox file) so the
    deferral never lingers as an uncommitted change waiting for the next Sleep
    cycle to sweep it in under an inferred trigger. ``label`` is what the
    ledger row calls the action — ``defer`` here, ``remind_later`` when a decay
    item's snooze routes through this path (R6).
    """
    from api.services import git_service

    kind = str(parsed.frontmatter.get("kind", "decay"))
    feedback = {**_feedback_refs(parsed.frontmatter, kind, label, request, settings.memory_path),
                "impact": _impact_bucket(settings, parsed.frontmatter)}

    days = request.remind_days
    if days is None:
        days = int(getattr(settings, "inbox_defer_days", 30) or 30)
    remind_after = str(date.today() + timedelta(days=max(1, int(days))))
    parsed.frontmatter["remind_after"] = remind_after
    parsed.frontmatter["updated_date"] = str(date.today())
    markdown_parser.write(path, parsed.frontmatter, parsed.body)

    rel = f"inbox/{path.name}"
    message = git_service.build_commit_message(
        f"Inbox deferral {date.today().isoformat()}",
        [f"{rel}: deferred until {remind_after} (trigger: inbox/deferred)"],
        authors=["user"],
        via=inbox_actor.via_trailer(),
    )
    try:
        await git_service.commit_paths(settings.memory_path, message, [rel])
    except Exception as exc:  # pragma: no cover - non-git workspace
        logger.warning(f"Inbox defer commit skipped: {exc}")
    _emit_resolution(parsed.frontmatter, item_id, kind, request, label, settings, **feedback)
    return {"status": "deferred", "id": item_id, "remindAfter": remind_after}


async def _resolve_decay(path, parsed, request, settings) -> tuple[str, bool]:
    """Port of the nudges.py decay branch (keep / archive).

    ``remind_later`` is routed to :func:`_defer` by :func:`resolve` (G113 R6,
    landed by G115 Phase 1) and never reaches here: the branch that used to
    live here wrote a ``snooze_until`` key no reader consulted, so the item
    stayed visible and the cycle committed "entity updated" for an entity it
    had not touched.
    """
    entity_id = parsed.frontmatter.get("entity_id", "")
    entity_path = settings.memory_path / "entities" / f"{entity_id}.md"

    if request.action == "keep_active" and entity_path.exists() and inbox_actor.is_sleep():
        # Ruling 29 (review 2026-10-17): Sleep's "still live" only stops the page reading as fading. It invents no
        # mention (age counts from when it was said, never from when it was read), reopens no claim and lifts no
        # confidence — that is the person's "still true" (G113 3c), theirs alone.
        entity = markdown_parser.parse(entity_path)
        entity.frontmatter["status"] = "active"
        markdown_parser.write(entity_path, entity.frontmatter, entity.body)
        path.unlink()

    elif request.action == "keep_active" and entity_path.exists():
        entity = markdown_parser.parse(entity_path)
        entity.frontmatter["status"] = "active"
        entity.frontmatter["confidence"] = max(
            entity.frontmatter.get("confidence", 0.5), 0.6
        )
        entity.frontmatter["last_referenced"] = str(date.today())
        # G147 (plan R-FD3): "still relevant" is the person's own act — it counts
        # as one more week the page came up, so a page kept once fades a little
        # slower than one never answered for. Dates, not a counter:
        # `decay_policy.mention_weeks` unions them with the page's episode weeks.
        entity.frontmatter[decay_policy.KEPT_ON_KEY] = decay_policy.record_keep(
            entity.frontmatter, str(date.today())
        )
        # G113 slice 3c: "still true" is a verdict on the CLAIM the decay nudge
        # was raised over, not just the entity's summary confidence — without
        # this, a `keep_active` left the claim itself faded (and, if decay had
        # already closed it, still closed) while the entity page read `active`.
        # One item is one question about the page, however many of its claims
        # were fading when it was raised or refreshed: the verdict reaches
        # every claim it covered (`claim_id` plus the refreshes' `claim_ids`).
        from api.services.inbox_generator import decay_claim_ids

        claim_ids = set(decay_claim_ids(parsed.frontmatter))
        body = entity.body
        if claim_ids:
            from api.services.claims import (
                MalformedClaimsBlockError,
                is_recovered_history,
                parse_claims,
                write_claims,
            )

            try:
                claims = parse_claims(body, strict=True)
            except MalformedClaimsBlockError:
                # A corrupt claims block (or one unreadable line) degrades this to a no-op claim refresh rather
                # than blocking the "still relevant" answer from clearing the decay nudge; the page is left as is.
                claims = None
            if claims:
                for c in claims:
                    # G148: a recovered entry is history the person's verdict cannot reopen — the decay item may
                    # predate the drop, and the fact's current successor is what "still true" speaks for.
                    if c.id in claim_ids and not is_recovered_history(c):
                        c.confidence = max(float(c.confidence or 0), 0.6)
                        if c.valid_to and not c.superseded_by:
                            c.valid_to = None  # faded, not replaced — reopen it
                body = write_claims(body, claims)
        markdown_parser.write(entity_path, entity.frontmatter, body)
        path.unlink()

    elif request.action == "archive" and entity_path.exists():
        entity = markdown_parser.parse(entity_path)
        entity.frontmatter["status"] = "archived"
        inbox_actor.stamp_page(entity.frontmatter, "archive")   # G118 slice 4: Sleep's judge says why
        markdown_parser.write(entity_path, entity.frontmatter, entity.body)
        path.unlink()

    else:
        # Unknown action on a decay item — fall through to deletion so a stray
        # entity-less decay nudge can still be cleared. A `resolve`/`answer`
        # carrying free text never reaches here any more: decay's question sets
        # `allow_other: False`, so `_normalize_decay_request` 400s it rather
        # than letting a "still relevant" answer be appended to the body while
        # the page stays `decaying` (final review H1).
        if entity_path.exists() and request.answer:
            entity = markdown_parser.parse(entity_path)
            entity.frontmatter["last_referenced"] = str(date.today())
            body = entity.body + f"\n\n{request.answer}"
            markdown_parser.write(entity_path, entity.frontmatter, body)
        path.unlink()

    return entity_id, False


async def _resolve_removal(path, parsed, request: InboxResolveRequest, settings) -> tuple[str, bool]:
    """``keep`` closes the question with no change to the entity — the
    browser's own diff produced this ask, not a belief to walk back. ``remove``
    archives the media entity: NEVER deletes the page (G129 row rule) — it may
    be claim-linked, and git keeps every version regardless of status.

    Finding 2 (G129 slice-2 final review): ``skip`` is an item-preserving
    no-op, like every sibling choice kind gives it (``_resolve_divergence``,
    ``_resolve_normalization``) — the item file is left on disk (unlinked
    nowhere below) so it is asked again later, and ``resolve()`` reports
    ``{"status": "skipped"}`` instead of committing anything.
    ``_action_label`` already computes ``label == "skip"`` for exactly this
    input; without this branch that label was never reachable — the request
    fell through to the "got an unrecognised optionKey/action" 400 below.
    """
    entity_id = str(parsed.frontmatter.get("entity_id", "") or "")
    entity_path = settings.memory_path / "entities" / f"{entity_id}.md"
    action = (request.action or "").strip().lower()
    key = (request.option_key or "").strip().lower()

    if action == "skip":
        return entity_id, True

    verb = key if key in ("keep", "remove") else (action if action in ("keep", "remove") else "")

    if not verb:
        raise HTTPException(
            400,
            f"A removal item takes optionKey 'keep' or 'remove'; got {key or action!r}.",
        )
    if verb == "remove" and entity_path.exists():
        entity = markdown_parser.parse(entity_path)
        entity.frontmatter["status"] = "archived"
        entity.frontmatter["last_referenced"] = str(date.today())
        inbox_actor.stamp_page(entity.frontmatter, "archive")
        markdown_parser.write(entity_path, entity.frontmatter, entity.body)
    path.unlink(missing_ok=True)
    return entity_id, False


# ---------- G141 PJ-6: follow-ups ----------

# The answers each follow-up takes by key; `remind_later` is routed to
# `_defer` by `resolve` before any of these is read.
_FOLLOWUP_KEYS = {"happened": ("done", "still", "stopped", "didnt"),
                  "milestone": ("done", "missed", "dropped"), "due": ("done", "missed", "dropped")}
#: The answers Sleep may give a follow-up from the person's words (ruling 29 part 2; mirrors ``inbox_tend``).
_SLEEP_FOLLOWUP_KEYS = {"happened": ("done", "still", "stopped"), "milestone": ("done", "missed", "dropped"),
                        "due": ("done", "missed", "dropped")}


def _said_day(items: list[dict] | None) -> date | None:
    """The day the person's quoted words were said: their conversation's own date."""
    from api.services import episode_ids

    for item in items or []:
        parsed = episode_ids.parse_episode_id(str((item or {}).get("episode") or ""))
        if parsed is not None:
            try:
                return date.fromisoformat(parsed[0])
            except ValueError:
                continue
    return None


# The closed grammar a free-text answer is read with — a word, then an
# optional day. Anything else on a thread is what happened, in the person's
# words; anything else on a milestone is refused (it has only four answers).
_FOLLOWUP_ANSWER = re.compile(
    r"^\s*(?:(?P<done>done|finished|completed)|(?P<missed>missed)|(?P<dropped>dropped|stopped|cancell?ed)"
    r"|(?P<still>still)|(?P<move>moved?(?:\s+it)?\s+to))\b[\s,.:;!-]*(?P<rest>.*)$", re.I | re.S)
FOLLOWUP_MILESTONE_GRAMMAR = "Say done, missed, dropped, or 'move it to <date>'"
FOLLOWUP_THREAD_MOVE = "A thread has no date to move. Say done, still going or stopped"
FOLLOWUP_BAD_DATE = "That date can't be read; try '<date>' or 'last Friday'"
FOLLOWUP_TWO_DAYS = "Say one day, or pick it with the date chip"
FOLLOWUP_NOT_HAPPENED = "The person said this did not happen"


def _read_followup_answer(answer: str, predicate: str, anchor) -> tuple[str, "date | None", str | None, str | None]:
    """Free text → `(verb, day, date_basis, target)` through the closed
    grammar and `when.resolve` (R-PJ6: Python decides every date, against
    `inbox_service`'s one clock). `verb` is an option key, `move`, or `note`
    (an unrecognised answer on a thread: the person's own words)."""
    from api.services import when

    m = _FOLLOWUP_ANSWER.match(answer)
    if m is None:
        if predicate != "happened":
            raise HTTPException(400, FOLLOWUP_MILESTONE_GRAMMAR)
        return "note", None, None, None
    rest = (m.group("rest") or "").strip()
    if m.group("move"):
        if predicate == "happened":
            raise HTTPException(400, FOLLOWUP_THREAD_MOVE)
        target, basis = when.resolve(rest, anchor, direction=when.FUTURE)
        if target is None or basis != "stated":
            raise HTTPException(400, FOLLOWUP_BAD_DATE)
        return "move", None, "stated", target.isoformat()
    if m.group("still"):
        if predicate != "happened":
            raise HTTPException(400, FOLLOWUP_MILESTONE_GRAMMAR)
        return "still", anchor.day, "person", None
    if m.group("done"):
        verb = "done"
    elif m.group("missed"):
        # A thread has no plan to miss: it stopped without finishing.
        verb = "stopped" if predicate == "happened" else "missed"
    else:
        verb = "stopped" if predicate == "happened" else "dropped"
    day, basis = when.resolve(rest, anchor, direction=when.PAST)
    if day is None:
        raise HTTPException(400, FOLLOWUP_BAD_DATE)
    return verb, day, ("stated" if basis == "stated" else "person"), None


async def _resolve_followup(path, parsed, request, settings, item_id: str,
                            label: str) -> tuple[str, bool, list[str], dict]:
    """A follow-up's answer, written through `progress` — the ONE event writer
    — as the person (`origin: clarification`, R-PJB13: an answer can arrive
    through `cicada_resolve_inbox`, relayed by an agent, so it is the inbox's
    human channel and never `companion_app`). Every day is today in the
    machine zone unless the answer names one; a done `due` is done on its own
    date. A claim that is gone or already settled makes the item a no-op
    (removed, nothing written). Returns the ledger's R-PJB24 grade and ids."""
    from datetime import time as dtime

    from api.services import bank_index, claim_expiry, episode_scrub, handshake, progress, when
    from api.services.claims import MalformedClaimsBlockError, parse_claims

    fm = parsed.frontmatter
    entity_id = str(fm.get("entity_id", "") or "")
    predicate = str(fm.get("predicate", "") or "")
    if (request.action or "").strip().lower() == "skip":
        return entity_id, True, [], {}
    memory = settings.memory_path
    page = resolve_entity_file(memory, entity_id)
    claim = None
    if page is not None and page.exists():
        try:
            claims = parse_claims(markdown_parser.parse(page).body, strict=True)
        except MalformedClaimsBlockError as exc:
            raise HTTPException(
                409, f"Cannot resolve {path.stem}: the claims block in entities/{entity_id}.md is malformed. "
                     "Fix the page by hand; the question has been kept.") from exc
        claim = _followup_claim(claims, str(fm.get("claim_id", "") or ""))
    settled = claim is None or bool(claim.superseded_by) or (
        predicate != "due" and (claim.valid_to is not None or (predicate == "happened" and claim.status != "ongoing")))
    sleep_words = _ANSWER_QUOTE.get() if inbox_actor.is_sleep() else None
    if settled and inbox_actor.is_sleep():
        # Sleep never removes a question without its own commit: a thread settled since stays for the next look.
        raise HTTPException(409, "The thread was settled since; nothing was written.")
    if settled:
        path.unlink(missing_ok=True)
        return entity_id, False, [], {}

    key = (request.option_key or "").strip().lower()
    answer = (request.answer or "").strip()
    if inbox_actor.is_sleep() and (not key or key not in _SLEEP_FOLLOWUP_KEYS.get(predicate, ()) or not sleep_words):
        # Ruling 29, part 2: Sleep answers a follow-up only with an option key, on the person's located words —
        # never a withdrawal ("that didn't happen"), a moved date or a note of its own.
        raise HTTPException(400, "Sleep settles a follow-up only by an option, on the person's own words.")
    tz_name = handshake.local_timezone() or "UTC"
    tz = when.zone(tz_name)
    today = date.today()        # the module's one clock (the tests pin it)
    anchor = when.Anchor(datetime.combine(today, dtime(12, 0), tzinfo=tz), "written", tz)
    target: str | None = None
    if key:
        allowed = _FOLLOWUP_KEYS.get(predicate, ())
        if key not in allowed:
            raise HTTPException(400, f"Unknown optionKey {key!r} for {path.stem}. Expected one of "
                                     f"{sorted((*allowed, 'remind_later'))}.")
        verb, day, basis = key, today, "person"
        if sleep_words:
            # Sleep's reading of the person's words: dated the day they said it, never the day Sleep read it.
            said = _said_day(sleep_words)
            if said is None:
                raise HTTPException(400, "Sleep settles a follow-up only on the person's dated words.")
            day, basis = said, "episode"
    elif answer:
        verb, day, basis, target = _read_followup_answer(answer, predicate, anchor)
    else:
        raise HTTPException(400, "Pick an answer, or say what happened")

    owner = _owner_observer(settings, memory)
    who = dict(observer=owner, origin=inbox_actor.claim_origin(), authored_by=inbox_actor.claim_author(), today=today,
               tz_name=tz_name)
    said_with = {"evidence": sleep_words} if sleep_words else {}
    extra_paths: list[str] = []
    if predicate == "happened":
        if verb in ("done", "stopped", "still"):
            result = progress.record_happening(
                memory, subject=entity_id, text=claim.text, status={"done": "done", "stopped": "dropped",
                                                                    "still": "ongoing"}[verb],
                participants=claim.participants, settles=None if verb == "still" else claim.id,
                day=day, date_basis=basis, **who, **said_with)
        elif verb == "didnt":
            result = progress.withdraw(memory, subject=entity_id, claim_id=claim.id, author="user",
                                       reason=FOLLOWUP_NOT_HAPPENED, origin="clarification", today=today)
        else:   # "note": the person's own words become the happening that settles the thread (G4)
            try:
                phrase, rest = when.split_phrase(answer)
            except when.TwoDates:
                raise HTTPException(400, FOLLOWUP_TWO_DAYS)
            text = episode_scrub.scrub(rest)[0].strip()
            if not text:
                raise HTTPException(400, "Say what happened")
            if when.has_relative(text):
                raise HTTPException(400, FOLLOWUP_TWO_DAYS)
            day, basis = today, "person"
            if phrase:
                day, _ = when.resolve(phrase, anchor, direction=when.PAST)
                if day is None:
                    raise HTTPException(400, FOLLOWUP_BAD_DATE)
                basis = "stated"
            name = str(fm.get("entity_name") or entity_id)
            # The REAL instant, never `anchor.instant` (noon today): two answers the same
            # day minted one `source_id` and staging rewrote the first episode in place,
            # staling its claim's span and losing the person's words (G141 final review).
            # The item id keys the note too, so even a same-second pair stays two episodes.
            now = datetime.combine(today, datetime.now(tz).time(), tzinfo=tz)
            ep = progress.write_note_episode(memory, answer, origin="inbox", title=f"Answer on {name}",
                                             now=now, key=path.stem)
            result = progress.record_happening(
                memory, subject=entity_id, text=text, status="done", settles=claim.id,
                participants=progress.link_participants(memory, text),
                evidence=[{"episode": ep, "quote": episode_scrub.scrub(answer)[0]}], day=day, date_basis=basis,
                **who)
            if result.get("action") in ("error", "not_found"):
                private_store.unlink(private_store.path(memory, ep), missing_ok=True)
                bank_index.invalidate()
            else:
                extra_paths.append(private_store.rel(ep))
    else:
        end = claim_expiry.stated_end(claim) if predicate == "due" else None
        slug = f"due-{end}" if predicate == "due" else str(claim.object or "")
        if verb == "move":
            result = progress.advance(memory, subject=entity_id, slug=slug, target=target, on=today,
                                      date_basis="stated", **who)
        else:
            if predicate == "due" and verb == "done" and key and end:
                day = date.fromisoformat(end)    # "Done (on its date)"
            result = progress.advance(memory, subject=entity_id, slug=slug, status=verb, on=day,
                                      date_basis=basis, **who, **said_with)
    if result.get("action") == "error":
        raise HTTPException(400, result.get("error") or "That couldn't be saved")
    if result.get("action") == "not_found":
        path.unlink(missing_ok=True)
        return entity_id, False, [], {}
    path.unlink(missing_ok=True)
    lines = [f"{p}: updated (source: {item_id}, trigger: inbox/followup/resolved)"
             for p in [*result.get("paths", []), *extra_paths]]
    return entity_id, False, lines, {
        "verdict_override": _followup_verdict(label, followup_human(claim)),
        "extra_refs": {"authored_by": claim.authored_by or "unknown", "date_basis": basis, "claim_id": claim.id}}


def _user_claim_id(entity_id: str, predicate: str, obj: str, today: str) -> str:
    """Stable id for a user-authored resolution claim (mirrors agentic_write)."""
    import hashlib

    digest = hashlib.sha1(
        f"{entity_id}\x00{predicate}\x00{obj}\x00user\x00{today}".encode("utf-8")
    ).hexdigest()[:8]
    return f"clm_{today}_user_{digest}"


def said_on(today: str) -> str:
    """The day an answer is TRUE from: today for the person's own answer; for Sleep's reading of the person's words,
    the day they said them (ruling 29, "read on time": when a conversation is read never changes the result —
    a March statement read in October is still March's). ``recorded_at`` stays today either way."""
    if not inbox_actor.is_sleep():
        return today
    day = _said_day(_ANSWER_QUOTE.get())
    return day.isoformat() if day is not None else today


def _close_on(old, *, by, day: str) -> None:
    """``_close_today`` at ``day`` — never before the claim's own ``valid_from`` (a statement older than the belief
    it answers closes it no earlier than the belief began)."""
    _close_today(old, by=by, today=max(day, str(old.valid_from or "")[:10] or day))


def _close_today(old, *, by, today: str) -> None:
    """Bi-temporally close ``old`` in favor of ``by``, but with ``valid_to``
    pinned to *today* (the resolution date) rather than ``_close``'s default of
    the winner's ``valid_from`` — a user resolving a conflict today closes the
    old belief today, regardless of when the winning claim was first observed.
    """
    from api.services.claim_reconciler import _close

    _close(old, by=by)
    old.valid_to = today
    inbox_actor.stamp_close(old)   # G118 slice 4: Sleep's settle keeps why, and who decided, on what it closed


def _page_claims_or_409(entity, path, entity_id: str, entity_path) -> list:
    """The page's claims, strictly. A corrupt claims block must never be silently overwritten — the answer rewrites the
    page (an LLM body synthesis on a body whose machine layer we could not read) and then deletes the question. So the
    whole resolve aborts: the entity stays byte-identical, the inbox item stays pending, and the user is told why."""
    from api.services.claims import MalformedClaimsBlockError, parse_claims

    try:
        return parse_claims(entity.body, strict=True)
    except MalformedClaimsBlockError as exc:
        logger.error(f"inbox resolve aborted, unparseable claims in {entity_path.name}: {exc}")
        raise HTTPException(
            409,
            f"Cannot resolve {path.stem}: the ```claims block in "
            f"entities/{entity_id}.md is malformed ({exc}). Fix the page by hand; "
            "the question has been kept.",
        ) from exc


_OPTION_EPISODE = re.compile(r"\bep_\d{4}-\d{2}-\d{2}_\d+\b")


def _option_episodes(option: dict, fm_item: dict) -> list[str]:
    """The conversation an offered value came from: the option's own, else the one an older option's description
    names, else the question's when this option is the value that raised it."""
    named = str(option.get("source_episode") or "")
    if not named:
        found = _OPTION_EPISODE.search(str(option.get("description") or ""))
        named = found.group(0) if found else ""
    if not named and str(option.get("claim_id") or "") == str(fm_item.get("claim_id") or ""):
        named = str(fm_item.get("source_episode") or "")
    return [named] if named else []


def _option_said_on(option: dict, today: str) -> str:
    """The day an offered value was said, which is when it is true from, never the day it was answered."""
    observed = str(option.get("observed_at") or "")[:10]
    try:
        return date.fromisoformat(observed).isoformat()
    except ValueError:
        return said_on(today)


def _hold_offered_value(option: dict, *, fm_item: dict, entity_id: str, name: str, predicate: str, claim_list: list,
                        settings, today: str, confirmed: bool, holds_now: bool = True):
    """The claim holding an offered value, written to ``claim_list`` if the page has none.

    The reconciler's ``CONFLICT_NUDGE`` leaves a new value only in the question (`claim_reconciler._place_claim`), so an
    answer that keeps it is what writes it. An open claim already saying that value is that claim, whatever its id. A
    value only offered, with no claim id, is prose: None.

    ``confirmed`` is the person's own answer. A value Sleep settled or the person only dismissed past stays as read, an
    extraction, and is never written as their act. ``holds_now`` is an answer saying the value is current, which a
    closed claim cannot carry; a dismissal says no such thing, so a closed claim of that value is enough there and
    nothing closed is reopened."""
    from api.services.claims import Claim

    claim_id = str(option.get("claim_id") or "")
    label = str(option.get("label") or "").strip()
    if not claim_id or not label:
        return None
    for claim in claim_list:
        if claim.id == claim_id:
            return claim
    for claim in claim_list:
        if (claim.predicate == predicate and (claim.valid_to is None or not holds_now)
                and str(claim.object or "").strip().casefold() == label.casefold()):
            return claim
    siblings = [c for c in claim_list if c.predicate == predicate and c.valid_to is None]
    held = Claim(
        id=claim_id,
        text=f"{predicates.predicate_phrase(predicate, name, label)}.",
        subject=entity_id,
        predicate=predicate,
        object=label,
        # The same belief slot as what it stands beside, so reconciliation sees one lineage.
        observer=siblings[0].observer if siblings else _owner_observer(settings, settings.memory_path),
        context=siblings[0].context if siblings else "general",
        source_trust="user_stated" if confirmed else "agent_extracted",
        origin=inbox_actor.claim_origin(),
        authored_by=inbox_actor.claim_author(),
        confidence=0.95 if confirmed else 0.6,
        valid_from=_option_said_on(option, today),
        recorded_at=today,
        source_episodes=_option_episodes(option, fm_item),
        # The words of the answer are the kept value's, never one's kept only as history, except under ``said_later``,
        # where they are where the offered value was said.
        evidence=(_quote_spans(settings.memory_path)
                  if holds_now or getattr(inbox_actor.current(), "rule", None) == "said_later" else []),
    )
    claim_list.append(held)
    return held


def _write_lost_values(options: list[dict], chosen: dict, winner, claim_list: list, by_id: dict, *, fm_item: dict,
                       entity_id: str, name: str, predicate: str, settings, today: str) -> bool:
    """A pick keeps one value; the others the question alone held are not lost (G98, question audit).

    Each is written as a closed claim: dated when it was said, never current, never the person's act (``confirmed``
    is False), ended where the kept value began (else the day of the answer). A respelling of the kept value is not a
    different value, so it is not written. True when a claim was added."""
    from api.services import value_words

    added = False
    for option in options:
        if option is chosen or str(option.get("key")) in _NOT_A_VALUE or not str(option.get("claim_id") or ""):
            continue
        if value_words.same_value([str(chosen.get("label") or ""), str(option.get("label") or "")]):
            continue
        held = _hold_offered_value(option, fm_item=fm_item, entity_id=entity_id, name=name, predicate=predicate,
                                   claim_list=claim_list, settings=settings, today=today, confirmed=False,
                                   holds_now=False)
        if held is None or held.id in by_id or held.valid_to is not None:
            continue   # already on the page, or already closed: nothing was lost
        said = str(held.valid_from or "")[:10]
        began = str(winner.valid_from or "")[:10] if winner is not None else ""
        # An earlier value ended where the kept one began; a later one the kept value outranks ends on the answer's day.
        end = began if began and began >= said else said_on(today)
        if winner is not None:
            _close_on(held, by=winner, day=end)
        else:
            held.valid_to = max(end, said)
            inbox_actor.stamp_close(held)
        added = True
    return added


def keep_values_of_closed_question(settings, fm_item: dict) -> list[str]:
    """A question closed because a later value won (``inbox_questions._refresh_one``) takes its file with it, and a
    value that only the question held would go with it (G98, question audit). Each such value is written to its page as
    a closed claim: dated when it was said, never current, never the person's act, ended where the value that won
    began. A respelling of a value the page has is not written. Returns the pages written (memory-relative); raises
    when a page cannot be read, so the caller leaves the question."""
    from api.services import page_lock, value_words
    from api.services.claims import parse_claims, write_claims

    memory_path = Path(settings.memory_path)
    entity_id = str(fm_item.get("entity_id") or "")
    entity_path = memory_path / "entities" / f"{entity_id}.md"
    options = [o for o in inbox_questions.normalize_options(fm_item.get("options"))
               if str(o.get("key")) not in _NOT_A_VALUE and str(o.get("claim_id") or "") and str(o.get("label") or "").strip()]
    if not entity_id or not options or not entity_path.exists():
        return []
    token = inbox_actor.set_actor(inbox_actor.Actor(rule="organic_resolution"))
    try:
        with page_lock.page_lock(memory_path):
            entity = markdown_parser.parse(entity_path)
            claim_list = parse_claims(entity.body, strict=True)   # a block that will not parse raises: nothing written
            name = str(entity.frontmatter.get("name", entity_id) or entity_id)
            raw = str(fm_item.get("predicate", "") or "description")
            predicate = predicates.load_normalizer(memory_path)(raw) or raw
            on_page = [c for c in claim_list if c.predicate == predicate]
            winner = max((c for c in on_page if c.valid_to is None), key=lambda c: str(c.valid_from or ""), default=None)
            today = str(date.today())
            added = False
            for option in options:
                label = str(option["label"])
                if any(c.id == option["claim_id"] or value_words.same_value([str(c.object or ""), label])
                       for c in on_page):
                    continue
                held = _hold_offered_value(option, fm_item=fm_item, entity_id=entity_id, name=name,
                                           predicate=predicate, claim_list=claim_list, settings=settings, today=today,
                                           confirmed=False, holds_now=False)
                if held is None or held.valid_to is not None:
                    continue
                said = str(held.valid_from or "")[:10]
                began = str(winner.valid_from or "")[:10] if winner is not None else ""
                end = began if began and began >= said else today
                if winner is not None:
                    _close_on(held, by=winner, day=end)
                else:
                    held.valid_to = max(end, said)
                    inbox_actor.stamp_close(held)
                added = True
            if not added:
                return []
            entity.body = write_claims(entity.body, claim_list)
            markdown_parser.write(entity_path, entity.frontmatter, entity.body)
    finally:
        inbox_actor.reset(token)
    return [f"entities/{entity_id}.md"]


def _kept_values_sentence(labels: list[str], predicate: str, name: str, today: str) -> str:
    """The sentence the prose is rewritten from when every answer stands. It names each one."""
    distinct = list({label.strip().casefold(): label.strip() for label in labels if label.strip()}.values())
    by = f"(confirmed by {inbox_actor.confirmed_by()} on {today})"
    if not distinct:
        return ""
    if len(distinct) == 1:
        return f"{predicates.predicate_phrase(predicate, name, distinct[0])} {by}."
    lead = "Both are true" if len(distinct) == 2 else "All are true"
    return f"{lead}: {', '.join(distinct[:-1])} and {distinct[-1]} {by}."


def _dismiss_informational(path, fm_item: dict, entity_id: str, settings) -> "_ConflictPlan":
    """Dismissing a question on a multi-valued predicate (G98/G115 R4): there is no winner to pick, so every value
    stands. Stage 3 keeps them open when the predicate was already multi; one raised while it was single-valued has
    its second value only in the question, and that value is written here. With none to write, no page is touched.
    Its G113 R3 grade is ``overruled``: the belief overruled is the extractor's "these values conflict"."""
    entity_path = settings.memory_path / "entities" / f"{entity_id}.md"
    if not entity_path.exists():
        return _ConflictPlan(entity_id, unlink=True)
    entity = markdown_parser.parse(entity_path)
    claim_list = _page_claims_or_409(entity, path, entity_id, entity_path)
    predicate_raw = str(fm_item.get("predicate", "") or "description")
    predicate = predicates.load_normalizer(settings.memory_path)(predicate_raw) or predicate_raw
    name = str(entity.frontmatter.get("name", entity_id) or entity_id)
    held = len(claim_list)
    today = str(date.today())
    for option in inbox_questions.normalize_options(fm_item.get("options")):
        if str(option.get("key")) not in _NOT_A_VALUE:
            _hold_offered_value(option, fm_item=fm_item, entity_id=entity_id, name=name, predicate=predicate,
                                claim_list=claim_list, settings=settings, today=today, confirmed=False,
                                holds_now=False)
    if len(claim_list) == held:
        return _ConflictPlan(entity_id, unlink=True)
    from api.services.claims import write_claims

    entity.body = write_claims(entity.body, claim_list)
    return _ConflictPlan(entity_id, entity_path=entity_path, entity=entity, claim_list=claim_list, sentence="",
                         name=name, today=today)


def _conflict_plan(path, parsed, request, settings) -> "_ConflictPlan":
    """Claim-aware conflict adjudication (§2.4).

    The chosen option decides what happens in the ``claims`` block FIRST — a
    winning claim is reinforced and every loser is bi-temporally closed, "both"
    keeps them all open with a context qualifier, and "neither"/free text writes
    a ``user_stated`` claim that closes them. Only then is a full sentence (not
    a raw button label — the old bug) fed to the LLM body rewrite. A value the answer keeps and only the question held
    is written then (:func:`_hold_offered_value`).

    Two requests are refused outright rather than interpreted: an ``option_key``
    that matches no option (400) and a resolve carrying neither a pick nor free
    text (400) — both used to land in the "neither" branch and close every
    competing claim. A claims block that will not parse aborts the resolve
    (409) with the page untouched and the question kept.
    """
    from api.services.claims import Claim, write_claims

    fm_item = parsed.frontmatter
    entity_id = str(fm_item.get("entity_id", "") or "")

    if request.action == "skip":
        return _ConflictPlan(entity_id, skipped=True)

    # Legacy pre-G60 conflict items carry neither `options` nor `question` —
    # there is nothing to pick from, so the strict "optionKey or answer
    # required" guard below would strand them behind an error toast forever.
    # `InboxCardView`'s bare Dismiss button (and the deprecated `/nudges` shim,
    # whose `NudgeResolveRequest` has no `optionKey` field at all) fire exactly
    # action="dismiss" with no key and no answer for such an item. Honor it the
    # old way: remove the item, touch no claims. A modern question item (has
    # `options` and/or a `question`) still gets the strict 400 below.
    if request.action == "dismiss" and (
        predicates.cardinality(settings.memory_path, str(fm_item.get("predicate", "") or "")) == "multi"
    ):
        return _dismiss_informational(path, fm_item, entity_id, settings)
    if request.action == "dismiss" and (
        not fm_item.get("options")
        and not str(fm_item.get("question", "") or "").strip()
        and not (request.option_key or "").strip()
        and not (request.answer or "").strip()
    ):
        return _ConflictPlan(entity_id, unlink=True)

    predicate_raw = str(fm_item.get("predicate", "") or "description")
    entity_path = settings.memory_path / "entities" / f"{entity_id}.md"
    options = inbox_questions.normalize_options(fm_item.get("options"))
    option_key = (request.option_key or "").strip()
    answer = (request.answer or "").strip()
    today = str(date.today())
    extra_lines: list[str] = []

    # A pick this function cannot make sense of must NEVER fall through to the
    # "neither" branch below — that branch permanently closes every competing
    # claim on the entity, and a typo'd/absent key is a client bug, not the
    # user saying "none of these". Reject loudly instead; nothing is written.
    known_keys = {str(o.get("key")) for o in options} | {"both", "neither"}
    if option_key and option_key not in known_keys:
        raise HTTPException(
            400,
            f"Unknown optionKey {option_key!r} for {path.stem}. Expected one of "
            f"{sorted(known_keys)}, or free text in `answer`.",
        )
    if not option_key and not answer:
        raise HTTPException(
            400,
            f"Resolving conflict {path.stem} requires an optionKey or a free-text "
            "answer (use optionKey='neither' to state that none are current, or "
            "action='defer'/'skip' to postpone).",
        )

    if not entity_path.exists():
        # Nothing to write into; clear the question rather than stranding it.
        return _ConflictPlan(entity_id, unlink=True, extra_lines=extra_lines)

    entity = markdown_parser.parse(entity_path)
    fm = entity.frontmatter
    name = str(fm.get("name", entity_id) or entity_id)
    normalize_predicate = predicates.load_normalizer(settings.memory_path)
    predicate = normalize_predicate(predicate_raw) or predicate_raw

    claim_list = _page_claims_or_409(entity, path, entity_id, entity_path)

    by_id = {c.id: c for c in claim_list}
    option_claims = [
        by_id[str(o["claim_id"])]
        for o in options
        if o.get("claim_id") and str(o["claim_id"]) in by_id
    ]
    chosen = next((o for o in options if str(o.get("key")) == option_key), None)

    sentence = answer or ""

    # Picking a real option is an AFFIRMATIVE choice whether or not that option
    # is claim-backed. Legacy (pre-G60) conflicts and every entity-path question
    # Stage 3's prose comparison raised before G98 carry `claim_id: None`
    # on all options; requiring a claim id here used to drop those picks into
    # the neither/free-text branch below, which stamped "none of these are
    # current" onto the page — the exact opposite of what the user said.
    def hold(option: dict):
        return _hold_offered_value(option, fm_item=fm_item, entity_id=entity_id, name=name, predicate=predicate,
                                   claim_list=claim_list, settings=settings, today=today,
                                   confirmed=not inbox_actor.is_sleep())

    if chosen is not None and option_key not in ("both", "neither"):
        from api.services import silence_close

        winner = hold(chosen)
        winner_was_there = winner is not None and winner.id in by_id
        open_losers = [c for c in option_claims if (winner is None or c.id != winner.id) and c.valid_to is None]
        actor = inbox_actor.current()
        if actor is not None and actor.rule == "same_value" and winner_was_there and not open_losers:
            # The same value said two ways, and the page already holds the one kept: nothing to write, no page line.
            return _ConflictPlan(entity_id, unlink=True, extra_lines=extra_lines)
        # Ruling 105 amended (2026-12-21): nobody answered. The value is kept, not confirmed: no more confident than it was.
        silent = actor is not None and actor.rule == silence_close.NEWEST
        if winner is not None:
            if silent:
                winner.unsure = today if actor.unsure else winner.unsure
            else:
                winner.confidence = max(winner.confidence, 0.9)
            if not inbox_actor.is_sleep():
                # G104 shape 3: the person's own pick, which no revision rule replaces (`Claim.picked`).
                winner.picked, winner.unsure = today, None
            # The person's words that picked it, when they came from a conversation (owner, 2026-10-14). Under
            # ``said_later`` the span is where the offered value was said, so a held value that wins takes none of it.
            if not (winner_was_there and actor is not None and actor.rule in ("said_later", silence_close.NEWEST)):
                winner.evidence = [*winner.evidence, *(e for e in _quote_spans(settings.memory_path)
                                                       if e not in winner.evidence)]
        closed_on_page = False
        for loser in option_claims:
            if winner is not None and loser.id == winner.id:
                continue
            if loser.valid_to is None:
                closed_on_page = True
                if winner is not None:
                    _close_on(loser, by=winner, day=said_on(today))
                else:
                    # The pick is claim-less, so there is no claim to point
                    # the supersession at — but the losing values are still
                    # no longer current, and leaving them open would just
                    # regenerate this question next cycle.
                    loser.valid_to = max(said_on(today), str(loser.valid_from or "")[:10] or today)
                    inbox_actor.stamp_close(loser)
                line = (
                    f"entities/{entity_id}.md: updated "
                    f"(source: {path.stem}, trigger: inbox/conflict/resolved)"
                )
                # The manifest is a set of paths, not a per-claim tally.
                if line not in extra_lines:
                    extra_lines.append(line)
        if _write_lost_values(options, chosen, winner, claim_list, by_id, fm_item=fm_item, entity_id=entity_id,
                              name=name, predicate=predicate, settings=settings, today=today):
            line = f"entities/{entity_id}.md: updated (source: {path.stem}, trigger: inbox/conflict/resolved)"
            if line not in extra_lines:
                extra_lines.append(line)
        # The chosen label IS the answer, claim-backed or not. Sleep's reading of the person's words says the day
        # they said it (ruling 29, read on time): the sentence is dated by the words, not by when they were read.
        said = said_on(today)
        sentence = (
            f"{predicates.predicate_phrase(predicate, name, chosen['label'])} "
            f"(confirmed by {inbox_actor.confirmed_by()} on {today}"
            + (f", as said on {said}" if said != today else "") + ")."
        )
        if inbox_actor.is_sleep() and winner_was_there and not closed_on_page:
            sentence = ""   # no value on the page changed: Sleep adds no line saying so
        if silent or (actor is not None and actor.rule == "said_later"):
            sentence = ""   # the reconciler's close, which writes claims only: nobody confirmed anything

    else:
        if option_key == "both":
            labels = []
            for option in options:
                if str(option.get("key")) in _NOT_A_VALUE:
                    continue
                claim = hold(option)
                if claim is None:
                    labels.append(str(option.get("label") or ""))
                    continue
                # A value just written copied the slot of what it stands beside: it takes its own, so the two coexist.
                if claim.context == "general" or claim.id not in by_id:
                    claim.context = f"as of {claim.valid_from or today}"
                if not inbox_actor.is_sleep():
                    claim.unsure = None
                labels.append(str(claim.object))
            sentence = _kept_values_sentence(labels, predicate, name, today) or sentence

        else:
            # `neither`, or free text with no option key.
            if answer:
                new_claim = Claim(
                    id=_user_claim_id(entity_id, predicate, answer, today),
                    text=f"{predicates.predicate_phrase(predicate, name, answer)}.",
                    subject=entity_id,
                    predicate=predicate,
                    object=answer,
                    # Keep the SAME belief slot (observer) as the claims being
                    # replaced so future reconciliation sees one lineage.
                    observer=option_claims[0].observer if option_claims else _owner_observer(settings, settings.memory_path),
                    context=option_claims[0].context if option_claims else "general",
                    source_trust="user_stated",
                    origin=inbox_actor.claim_origin(),
                    authored_by=inbox_actor.claim_author(),
                    confidence=0.95,
                    valid_from=said_on(today),
                    recorded_at=today,
                    evidence=_quote_spans(settings.memory_path),
                )
                for loser in option_claims:
                    if loser.valid_to is None:
                        _close_on(loser, by=new_claim, day=said_on(today))
                claim_list.append(new_claim)
                sentence = (
                    f"{predicates.predicate_phrase(predicate, name, answer)} "
                    f"(stated by {inbox_actor.confirmed_by()} on {today})."
                )
            else:
                for loser in option_claims:
                    if loser.valid_to is None:
                        loser.valid_to = today
                        inbox_actor.stamp_close(loser)
                if str(fm_item.get("asks") or "") == "still":
                    # "Not anymore" on a "still?" question ends ONE value: the sentence the prose is rewritten from
                    # names only it, never "none of the values" (an interest or a job beside it stays).
                    from api.services import still_questions

                    label = next((str(o.get("label") or "") for o in options
                                  if str(o.get("key")) not in ("both", "neither")), "")
                    sentence = still_questions.ended_sentence(predicate, name, label, today)
                else:
                    sentence = (
                        f"None of the previously recorded values for "
                        f"'{predicate}' are current as of {today}."
                    )

    entity.body = write_claims(entity.body, claim_list)

    return _ConflictPlan(entity_id, extra_lines=extra_lines, entity_path=entity_path, entity=entity,
                         claim_list=claim_list, sentence=sentence, name=name, today=today)


async def _conflict_synthesis(item_id: str, request: InboxResolveRequest, settings: Settings) -> "_Synthesis | None":
    """The conflict answer's prose rewrite — the one model call an inbox answer makes — run BEFORE the bank's write
    admission is taken (G183 round 1: no admission spans a model call). It plans the answer on the page and item as
    they are now and synthesizes from that; the admitted pass plans again and uses the prose only when every input
    it was made from and for is unchanged (``_synthesis_basis``: item, pick, entity, body, sentence, date) —
    otherwise the safe fallback, never prose made for another answer or another page.
    None for anything that is not a conflict answer with a sentence, and for any plan this pass cannot make (the
    admitted pass raises it properly)."""
    if (request.action or "").strip().lower() in ("defer", "remind_later", "skip"):
        return None
    path = _inbox_dir(settings.memory_path) / f"{item_id}.md"
    try:
        parsed = markdown_parser.parse(path)
        if str(parsed.frontmatter.get("kind", "decay")) != "conflict":
            return None
        plan = _conflict_plan(path, parsed, request, settings)
    except Exception:  # noqa: BLE001 — a 4xx/409 is the admitted pass's to raise
        return None
    if plan.entity is None or not plan.sentence:
        return None
    from api.services import conflict_resolver

    from api.services import entity_article, entity_body
    from api.services.claims import strip_claims_block
    page_sections = entity_body.parse_sections(strip_claims_block(plan.entity.body))
    if entity_article.stamped(plan.entity.frontmatter, page_sections):
        # An article page's lead is the article writer's (`entity_article`): no rewrite. The admitted pass writes the
        # answer's sentence as a Key Fact (`_answer_as_key_fact`), where every later merge keeps it.
        return None
    if getattr(settings, 'summary_synthesis_enabled', False):
        if entity_body.has_human_prose(plan.entity.frontmatter, page_sections):
            return None

    try:
        new_body = await conflict_resolver._synthesize_entity_update(
            entity_name=plan.name,
            entity_type=plan.entity.frontmatter.get("type", "concept"),
            existing_body=plan.entity.body,
            new_description=plan.sentence,
            new_history_entries=[],
            source_reference_date=plan.today,
            settings=settings,
            # G194 A1: the person's answer is said today; the page keeps the day it was last mentioned.
            page_last_referenced=str(plan.entity.frontmatter.get("last_referenced") or "") or None,
            source_dates_seen=[plan.today] if plan.today else None,
            today=plan.today or None,
        )
    except Exception:  # noqa: BLE001 — the fallback below is the answer's floor
        new_body = None
    return _Synthesis(basis=_synthesis_basis(item_id, request, plan), new_body=new_body) if new_body else None


def _is_article_page(entity) -> bool:
    from api.services import entity_article, entity_body
    from api.services.claims import strip_claims_block

    return entity_article.stamped(entity.frontmatter, entity_body.parse_sections(strip_claims_block(entity.body)))


def _answer_as_key_fact(body: str, sentence: str) -> str:
    """The person's answer on an article page (G194): a Key Fact, never free text appended to the last section — the
    next merge rebuilds that section from its bullets and would drop it, and for a pick with no claim this sentence is
    the only record of the answer. The lead and Article are kept exactly, so the page stays the writer's."""
    from api.services import entity_body
    from api.services.claims import preserve_claims_blocks, strip_claims_block

    sections = entity_body.parse_sections(strip_claims_block(body))
    # Only Key Facts changes, by one appended bullet: no section is rebuilt from its bullets, so the free text a
    # legacy writer left in Key Facts or History (kept on purpose, `entity_article.record_sections`) stays exactly.
    sentence = " ".join(str(sentence or "").split())
    facts = (sections.get("Key Facts") or "").rstrip()
    if not sentence or entity_body._normalize_fact(sentence) in {
            entity_body._normalize_fact(f) for f in entity_body._bullet_lines(facts)}:
        return body
    sections["Key Facts"] = (facts + "\n" if facts else "") + entity_body._bullets_block([sentence])
    return preserve_claims_blocks(body, entity_body.render_sections(sections))


def _synthesis_basis(item_id: str, request: InboxResolveRequest, plan: "_ConflictPlan") -> tuple:
    """Everything the prose was made from and for (fix round 2): the item and the person's pick, the entity and its
    name and type, the planned body (claims written), the selected-answer sentence, the date and the day the page was
    last mentioned (G194 A1 puts it in the prompt). Prose is reused only when every part is the same when the answer is
    written — a changed option label, item or page gets the fallback."""
    return (item_id, (request.option_key or "").strip(), (request.answer or "").strip(), plan.entity_id, plan.name,
            str(plan.entity.frontmatter.get("type", "concept")), plan.entity.body, plan.sentence, plan.today,
            str(plan.entity.frontmatter.get("last_referenced") or ""))


@dataclass
class _Synthesis:
    basis: tuple    # `_synthesis_basis` of the plan the prose was synthesized from
    new_body: str


@dataclass
class _ConflictPlan:
    entity_id: str
    skipped: bool = False
    unlink: bool = False
    extra_lines: list = field(default_factory=list)
    entity_path: Path | None = None
    entity: object = None
    claim_list: list = field(default_factory=list)
    sentence: str = ""
    name: str = ""
    today: str = ""


async def _resolve_conflict(path, parsed, request, settings, synthesis: "_Synthesis | None" = None,
                            ) -> tuple[str, bool, list[str]]:
    """Claim-aware conflict adjudication, written inside the bank's write admission. ``synthesis`` is the prose
    rewrite made before admission (:func:`_conflict_synthesis`); it is used only when the answer planned now has the
    same inputs it was made for (:func:`_synthesis_basis`) — no model call is made here."""
    from api.services.claims import write_claims

    plan = _conflict_plan(path, parsed, request, settings)
    if plan.skipped:
        return plan.entity_id, True, []
    if plan.unlink:
        path.unlink()
        return plan.entity_id, False, plan.extra_lines
    entity, sentence, claim_list = plan.entity, plan.sentence, plan.claim_list
    fm, today, entity_path = entity.frontmatter, plan.today, plan.entity_path
    entity_id, extra_lines = plan.entity_id, plan.extra_lines

    new_body = None
    if sentence:
        if synthesis is not None and synthesis.basis == _synthesis_basis(path.stem, request, plan):
            new_body = synthesis.new_body
        if not new_body and _is_article_page(entity):
            new_body = _answer_as_key_fact(entity.body, sentence)
        if not new_body:
            # Safe fallback: dedup guard instead of blind append.
            new_body = (
                entity.body.rstrip() + f"\n\n{sentence}"
                if sentence not in entity.body
                else entity.body
            )

    if new_body is not None:
        # The synthesizer only ever returns prose; re-attach the machine layer
        # so an LLM rewrite can never drop the claims block.
        new_body = write_claims(new_body, claim_list)

    from api.services import silence_close

    actor = inbox_actor.current()
    if actor is None or actor.rule != silence_close.NEWEST:   # silence is no mention: the page fades as it did
        fm["last_referenced"] = today
    fm["version"] = int(fm.get("version", 1) or 1) + 1
    markdown_parser.write(entity_path, fm, new_body or entity.body)

    path.unlink()
    return entity_id, False, extra_lines


async def _resolve_divergence(path, parsed, request, settings, item_id: str) -> tuple[str, bool, list[str]]:
    """G113 slice 3: "I'm reading something different" — a two-claim variant
    of `_resolve_conflict` for the narrow case Sleep already writes a
    dedicated nudge for (`inbox_generator.py`'s `divergence_nudge` branch):
    exactly one NEW claim (`claim_id`) against exactly one EXISTING one
    (`existing_claim_id`). Mirrors `_resolve_conflict`'s shape (parse → mutate
    → `write_claims` → `markdown_parser.write`) rather than reusing it,
    because the two-claim case has no options list to fall back on and no LLM
    body synthesis — a divergence never rewrites the entity's prose.
    """
    from api.services.claims import MalformedClaimsBlockError, parse_claims, write_claims

    fm = parsed.frontmatter
    entity_id = _opt_str(fm.get("entity_id")) or ""
    key = (request.option_key or "").strip()

    if request.action == "skip":
        return entity_id, True, []
    if request.action == "dismiss" or key not in ("0", "1", "2"):
        # An unrecognised key is a client bug, not a "none of these" answer —
        # `_resolve_conflict` treats the analogous case as a 400 for a modern
        # question item, but a divergence item always has exactly 3 fixed
        # options and no free-text path, so there is nothing to interpret.
        # Removing the item without touching claims is the same "clear the
        # question" behaviour `_resolve_conflict` gives a missing entity page.
        path.unlink(missing_ok=True)
        return entity_id, False, []

    entity_path = settings.memory_path / "entities" / f"{entity_id}.md"
    if not entity_path.exists():
        path.unlink(missing_ok=True)
        return entity_id, False, []

    entity = markdown_parser.parse(entity_path)
    try:
        # strict=True: parse_claims defaults to strict=False (silently
        # degrades a malformed block to []) — `_resolve_conflict` passes
        # strict=True precisely so a malformed block ABORTS the resolve
        # instead of silently treating a real claims block as empty and
        # skipping the write. Omitting it here would never raise, and the
        # 409 branch below would be dead code.
        claims = parse_claims(entity.body, strict=True)
    except MalformedClaimsBlockError as exc:
        raise HTTPException(status_code=409, detail=f"claims block on {entity_id} will not parse: {exc}") from exc
    by_id = {c.id: c for c in claims}
    new = by_id.get(_opt_str(fm.get("claim_id")) or "")
    existing = by_id.get(_opt_str(fm.get("existing_claim_id")) or "")
    today = str(date.today())
    if new is not None and new.context == phone_numbers.ASKED:
        # Ruling 55: the number waited closed on the page; the answer opens it or leaves it closed, in the
        # person's own hand. "1" also ends the one it was asked against; "2" keeps both.
        if key == "0":
            new.context = phone_numbers.REFUSED
            if existing is not None:
                existing.confidence = max(float(existing.confidence or 0), 0.9)
        elif key == "1" and existing is not None and existing.valid_to is not None:
            # "Use the new one", answered after the one it was asked against was itself replaced: it was right for a
            # while. History, in the person's hand; the number that replaced them both stays current.
            new.context, new.source_trust, new.origin = "general", "user_stated", "clarification"
            new.valid_to, new.superseded_by = existing.valid_to, existing.superseded_by
        else:
            new.context, new.valid_to, new.source_trust, new.origin = "general", None, "user_stated", "clarification"
            new.confidence = max(float(new.confidence or 0), 0.9)
            if key == "1" and existing is not None:
                _close_today(existing, by=new, today=today)
        efm = entity.frontmatter
        efm["last_referenced"] = today
        efm["version"] = int(efm.get("version", 1) or 1) + 1
        markdown_parser.write(entity_path, efm, write_claims(entity.body, claims))
    elif new is not None and existing is not None:
        if key == "0":  # keep my statement: the new reading loses
            _close_today(new, by=existing, today=today)
            existing.confidence = max(float(existing.confidence or 0), 0.9)
            if not inbox_actor.is_sleep():
                existing.picked = today   # G104 shape 3 (`Claim.picked`)
        elif key == "1":  # update: my old statement loses
            _close_today(existing, by=new, today=today)
            new.confidence = max(float(new.confidence or 0), 0.9)
            if not inbox_actor.is_sleep():
                new.picked = today
        elif new.predicate == "milestone" or existing.predicate == "milestone":
            # A milestone slot holds ONE state (R-PJ4): "both true" cannot
            # leave two open heads on one slug — the read model and PATCH
            # /milestones/{slug} key on it (G141 final review). The agent's
            # reading loses; the person's head stays.
            from api.services.claim_reconciler import is_human

            loser, winner = (existing, new) if is_human(new) and not is_human(existing) else (new, existing)
            _close_today(loser, by=winner, today=today)
        else:  # both true — different context
            for c in (existing, new):
                if not c.context or c.context == "general":
                    c.context = f"as of {c.valid_from or today}"
        efm = entity.frontmatter
        efm["last_referenced"] = today
        efm["version"] = int(efm.get("version", 1) or 1) + 1
        markdown_parser.write(entity_path, efm, write_claims(entity.body, claims))
    path.unlink(missing_ok=True)
    return entity_id, False, [f"entities/{entity_id}.md: updated (source: {path.stem}, trigger: inbox/divergence/resolved)"]


async def _resolve_normalization(path, parsed, request, settings, item_id: str,
                                 label: str) -> tuple[str, bool, list[str], bool]:
    """G113 slice 3: confirm/reject a predicate fold `claim_reconciler` already
    applied. `0` (correct fold) leaves every claim and the synonym map as they
    are — the fold already happened at extraction time — and records the pair
    in `_predicates.yaml`'s `confirmed_folds`, so Sleep never asks about it
    again (G98/G115: one question per pair per bank). `1` (wrong fold) is the
    substantive branch: it un-merges the raw label from the synonym map, adds it
    as its own canonical predicate (R4 — never delete the entity's history,
    just stop folding the label going forward), and repoints every claim the
    question covers (the one that opened it plus `covered_claims`) back onto
    the raw (now canonical) predicate.

    The answer is ONE page-lock section in a worker thread, inside the request's
    write admission, from re-reading the item, the map and the pages through its
    own `user` commit (G98/G115 review rounds 1–2, G183): another page writer
    cannot take the person's repoint into its own commit, two answers cannot lose
    each other's map edit, and Sleep cannot open its window in between. Returns
    ``(entity_id, skipped, extra_lines, committed)`` — committed here, so
    :func:`resolve` does not commit it again.
    """
    import asyncio

    entity_id = _opt_str(parsed.frontmatter.get("entity_id")) or ""
    if request.action == "skip":
        return entity_id, True, [], False
    entity_id = await asyncio.to_thread(_answer_normalization, path, request, settings, label)
    return entity_id, False, [], True


def _answer_normalization(path: Path, request, settings, label: str) -> str:
    """The body of :func:`_resolve_normalization`. It runs inside :func:`resolve`'s
    admitted transaction (G183 — the coded refusal was given there, and a window
    cannot open under the hold), then holds the bank's page lock and git's write
    lock (the documented order: admission → page → git) from the re-read through
    its commit, so its dirty snapshot never waits for git between other writers."""
    from api.services import git_service, page_lock
    from api.services.claims import MalformedClaimsBlockError, parse_claims, write_claims
    memory = settings.memory_path
    with page_lock.page_lock(memory), git_service.write_lock(memory):
        if not path.exists():
            raise HTTPException(404, f"Inbox item {path.stem} not found")
        fm = markdown_parser.parse(path).frontmatter   # as it is now, not as the request first read it
        entity_id = _opt_str(fm.get("entity_id")) or ""
        key = (request.option_key or "").strip()
        raw = _opt_str(fm.get("raw_predicate")) or ""
        raw_slug = predicates._slugify_predicate(raw)
        # An item from before the pair was persisted: the fold it asks about is
        # the one the map applies now — never repoint a claim on a guess.
        canonical = _opt_str(fm.get("canonical_predicate")) or (predicates.load_normalizer(memory)(raw) if raw else "")
        is_fold = bool(raw_slug and canonical and raw_slug != canonical)
        refs = fold_claims(fm)
        item_rel = path.relative_to(memory).as_posix()
        pages = list(dict.fromkeys(f"entities/{e}.md" for e, _ in refs))
        tracked = (memory / ".git").exists()
        before = None
        if tracked:
            owned = [predicates.RUNTIME_FILE, item_rel, *pages]
            before = {rel: ((memory / rel).read_bytes() if (memory / rel).is_file() else None)
                      for rel in git_service.dirty_paths_sync(memory, *owned)}
        manifest = f"{predicates.RUNTIME_FILE}: updated (source: {path.stem}, trigger: inbox/normalization/resolved)"
        extra: list[str] = []

        if key == "0" and is_fold:
            def confirm(data: dict) -> bool:
                confirmed = data.get("confirmed_folds")
                confirmed = dict(confirmed) if isinstance(confirmed, dict) else {}
                if confirmed.get(raw_slug) == canonical:
                    return False
                confirmed[raw_slug] = canonical
                data["confirmed_folds"] = confirmed
                return True

            if predicates.update_runtime_map(memory, confirm):
                extra.append(manifest)
        elif key == "1" and is_fold:  # wrong fold — keep the raw predicate separate
            def split(data: dict) -> bool:
                # Every spelling the normalizer folds onto this pair goes, the
                # way the pair was deduplicated (`predicates.fold_key`): a key
                # whose slug is the raw label's and which maps to the questioned
                # canonical — never another label's fold.
                syn = {str(k): v for k, v in (data.get("synonyms") or {}).items()}
                for k in list(syn):
                    if predicates.fold_key(k, str(syn[k])) == (raw_slug, canonical):
                        syn.pop(k)
                canon = [str(c) for c in (data.get("canonical") or [])]
                if raw_slug not in canon:
                    canon.append(raw_slug)
                data["synonyms"], data["canonical"] = syn, canon
                if isinstance(data.get("confirmed_folds"), dict):
                    data["confirmed_folds"].pop(raw_slug, None)
                return True

            predicates.update_runtime_map(memory, split)
            extra.append(manifest)
            by_entity: dict[str, set[str]] = {}
            for eid, cid in refs:
                by_entity.setdefault(eid, set()).add(cid)
            for eid, claim_ids in by_entity.items():
                entity_path = memory / "entities" / f"{eid}.md"
                if not entity_path.exists():
                    continue
                entity = markdown_parser.parse(entity_path)
                try:
                    claims = parse_claims(entity.body, strict=True)
                except MalformedClaimsBlockError:
                    claims = []
                hit = False
                for c in claims:
                    # A covered claim is repointed only while it still carries the
                    # folded predicate — never one an answer has since moved.
                    if c.id in claim_ids and c.predicate == canonical:
                        c.predicate = raw_slug
                        hit = True
                if hit:
                    efm = entity.frontmatter
                    efm["version"] = int(efm.get("version", 1) or 1) + 1
                    markdown_parser.write(entity_path, efm, write_claims(entity.body, claims))
                    extra.append(f"entities/{eid}.md: updated (source: {path.stem}, trigger: inbox/normalization/resolved)")
        path.unlink(missing_ok=True)
        if tracked:
            git_service.commit_resolution_sync(memory, entity_id, f"inbox/normalization/resolved:{label}", extra,
                                               paths=[item_rel], before=before)
    return entity_id


async def _resolve_name(path, parsed, request, settings) -> tuple[str, bool, list[str]]:
    """A placeholder person's question, "What's the name of your partner?" (``asks: name``, `role_people`).

    A typed name (``answer``, through ``resolve`` or ``answer``) names the page: exactly one person page already
    called that (name or alias) takes it in through the one merge primitive — the person's answer is the evidence —
    and any other name renames the page, its claims, edges and every reference following. ``rather_not_say`` (or a
    dismiss) keeps it as a role page, titled by the role, never asked again. Returns ``(page id, skipped, manifest
    lines)``; the page and every path the answer wrote or removed are committed as the person's."""
    import asyncio

    from api.services import role_people
    from api.services.claims import MalformedClaimsBlockError

    fm = parsed.frontmatter
    page_id = str(fm.get("entity_id", "") or "")
    role_key = str(fm.get("owner_role", "") or "")
    action = (request.action or "").strip().lower()
    key = (request.option_key or "").strip()
    answer = (request.answer or "").strip()
    if action == "skip":
        return page_id, True, []
    if not (settings.memory_path / "entities" / f"{page_id}.md").is_file():
        raise HTTPException(404, f"The page this question was about is gone ({page_id})")
    owner_fm = await asyncio.to_thread(role_people.owner_frontmatter, settings.memory_path, settings)
    if answer and action in ("answer", "resolve"):
        try:
            outcome = role_people.answer_name(settings.memory_path, page_id, role_key, answer, owner_fm)
        except role_people.NotAName as exc:
            raise HTTPException(400, f"{str(exc).capitalize()}: type the person's name, or choose "
                                     f"\"{role_people.DECLINE_LABEL}\".")
        except MalformedClaimsBlockError as exc:
            raise HTTPException(409, f"A page has an unreadable claims block; repair it before naming ({exc})")
        trigger = "inbox/clarification/resolved:answer"
    elif key == role_people.DECLINE_KEY or action == "dismiss":
        outcome = role_people.decline(settings.memory_path, page_id, role_key, owner_fm)
        trigger = "inbox/clarification/resolved:rather_not_say"
    else:
        raise HTTPException(400, "Type the person's name, or choose \"I'd rather not say\".")
    path.unlink()
    verb = "removed (merged)" if outcome.action == "merged" else "removed (renamed)"
    lines = [f"{rel}: {verb} (trigger: {trigger})" if rel == outcome.removed else f"{rel}: updated (trigger: {trigger})"
             for rel in outcome.paths if rel != f"entities/{outcome.page_id}.md"]
    lines += [f"{rel}: created (trigger: {trigger})" for rel in outcome.suggested]
    return outcome.page_id, False, lines


async def _resolve_speaker(path, parsed, request, settings) -> tuple[str, bool, list[str]]:
    """ROR-142: "Who was Speaker 1 in <meeting>?" (``asks: speaker``, `meeting_speakers`). A typed name, or an option
    naming one, is stored for the meeting's file and relabels the stored meeting in place (a revision Sleep reads where
    it changed); "Someone I don't know" (or a dismiss) is remembered and never asked again. Returns
    ``(episode id, skipped, manifest lines)``, every path the answer wrote committed as the person's."""
    import asyncio

    from api.services import meeting_speakers, owner_identity

    fm = parsed.frontmatter
    episode_id = str(fm.get("source_episode", "") or "")
    action = (request.action or "").strip().lower()
    key = (request.option_key or "").strip()
    answer = (request.answer or "").strip()
    if action == "skip":
        return episode_id, True, []
    if not answer and key.startswith("name:"):
        answer = next((str(o.get("label") or "") for o in fm.get("options") or []
                       if isinstance(o, dict) and o.get("key") == key), "")
    if answer and action in ("answer", "resolve", ""):
        owner = await asyncio.to_thread(owner_identity.owner_name, settings.memory_path, settings)
        try:
            lines = await asyncio.to_thread(meeting_speakers.answer, settings.memory_path, fm, answer, owner=owner)
        except meeting_speakers.NotAName as exc:
            raise HTTPException(400, f"{str(exc).capitalize()}: type their name, or choose "
                                     f"\"{meeting_speakers.DECLINE_LABEL}\".")
        trigger = "inbox/clarification/resolved:answer"
    elif key == meeting_speakers.DECLINE_KEY or action == "dismiss":
        lines = await asyncio.to_thread(meeting_speakers.decline, settings.memory_path, fm)
        trigger = f"inbox/clarification/resolved:{meeting_speakers.DECLINE_KEY}"
    else:
        raise HTTPException(400, f"Type their name, or choose \"{meeting_speakers.DECLINE_LABEL}\".")
    path.unlink()
    return episode_id, False, [f"{line} (trigger: {trigger})" for line in lines]


async def _resolve_where_to_check(path, parsed, request, settings) -> tuple[str, bool, list[str]]:
    """G61 "Where to check" (ruling 36 D5; owner 2026-10-22: one grouped review). The item lists waiting links as
    ``rows`` (each its page, link, kind and evidence). ``row`` names the one answered; without it, every row is.
    ``yes`` takes each answered row's link on its page (``accepted`` — their own account for a picture, a tracked
    source for ruling 26); ``no`` or a dismiss removes it, remembered as the person's removal, so nothing proposes it
    again. A link already taken or removed on its page is left as it is. The item keeps the rows not answered (and is
    removed when none is left). ``skip`` writes nothing. Returns ``(first page id, skipped, manifest lines)``."""
    from api.services import source_proposals

    fm = parsed.frontmatter
    rows = [r for r in fm.get("rows") or [] if isinstance(r, dict)]
    action = (request.action or "").strip().lower()
    key = (request.option_key or "").strip()
    if action == "skip":
        return str(rows[0].get("page") or "") if rows else "", True, []
    if key == source_proposals.YES and action in ("resolve", "answer", ""):
        take = True
    elif key == source_proposals.NO or action == "dismiss":
        take = False
    else:
        raise HTTPException(400, "Choose yes or no.")
    wanted = (request.row or "").strip()
    target = [r for r in rows if r.get("id") == wanted] if wanted else rows
    if not target:
        raise HTTPException(404, "That link is no longer waiting in this question.")
    # In this thread, holding the page lock (re-entrant within a thread: Sleep's settle already holds it here).
    pages = source_proposals.answer_rows(settings.memory_path, target, take)
    left = [r for r in rows if r not in target]
    if left:
        source_proposals._write_item(path, dict(fm), left, review=bool(fm.get(source_proposals.REVIEW)))
    else:
        path.unlink()
    trigger = f"inbox/clarification/resolved:{'yes' if take else 'no'}"
    first = pages[0] if pages else str(target[0].get("page") or "")
    return first, False, [f"entities/{p}.md: updated (trigger: {trigger})" for p in pages[1:]]


# ---------- G235: what may be sensitive, the person's alone ----------


async def _resolve_sensitive(path, parsed, request, settings, label: str, before) -> tuple[str, bool, bool]:
    """``remove`` takes the flagged text out of the row's conversation and everything that repeated it; ``keep`` leaves
    it and remembers. ``row`` names one conversation; without it, every row is answered. ``skip`` writes nothing. Commits
    its own answer: the item, the conversations and the pages together, as the person's."""
    import asyncio

    from api.services import sensitive_flags

    if label == "skip":
        return "", True, False
    if label not in (sensitive_flags.REMOVE, sensitive_flags.KEEP):
        raise HTTPException(400, f"This takes optionKey 'remove' or 'keep'; got {label!r}.")
    rows = [r for r in parsed.frontmatter.get("rows") or [] if isinstance(r, dict)]
    wanted = (request.row or "").strip()
    target = [r for r in rows if r.get("id") == wanted] if wanted else rows
    if not target:
        raise HTTPException(404, "That conversation is no longer waiting in this review.")
    try:
        done = await asyncio.to_thread(sensitive_flags.answer, settings.memory_path, path, dict(parsed.frontmatter), target,
                                       label, before)
    except sensitive_flags.RemovalRefused as exc:
        raise HTTPException(409, str(exc)) from exc
    if done["failed"]:
        raise HTTPException(409, "Some of this could not be taken out. It is still there; try again.")
    return "", False, True


async def _resolve_chat_follow(path, parsed, settings, label: str, before, answer: str | None = None
                               ) -> tuple[str, bool, bool]:
    """G251: a length (``today``, ``week``, ``month``, ``always``, ``until``; the old ``yes`` is a week) lets Cicada
    follow the chat for that long (the app then finds it and ticks it), ``not_now`` may be asked again after a week,
    ``never`` is never asked again. ``answer`` is the end time the app sends for ``today`` and ``until`` (ISO 8601 with
    an offset); ``until`` without a future one is a 400. Commits the retired question and the request together, as the
    person's."""
    import asyncio

    from api.services import chat_follow, git_service

    entity_id = str(parsed.frontmatter.get("entity_id", "") or "")
    if label == "skip":
        return entity_id, True, False
    try:
        paths = await asyncio.to_thread(chat_follow.answer, settings.memory_path, path, dict(parsed.frontmatter), label,
                                        (answer or "").strip() or None)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    message = git_service.build_commit_message(
        f"Inbox resolution (chat_follow) {date.today().isoformat()}",
        [f"{p}: {'removed' if p.startswith('inbox/') else 'updated'} (trigger: {chat_follow.TRIGGER_ANSWER}:{label})"
         for p in paths], authors=["user"])
    await asyncio.to_thread(chat_follow.commit, settings.memory_path, message, paths, before=before)
    bank_index.invalidate(settings.memory_path)
    return entity_id, False, True


async def _resolve_decision(path, parsed, request, settings, label: str, before) -> tuple[str, bool, bool]:
    """Owner 2026-12-01: the person's answer to an agent's open decision (`decisions`), in the app or relayed by an
    agent from their words. Kept in ``inbox/decided/`` for the asker, and as one episode Sleep reads (the person's turn
    when they answered in the app, the relaying agent's when it carried it). Commits its own answer: the retired item,
    the record, the answer's episode and the relay episode, as the person's (and the relaying agent's)."""
    import asyncio

    from api.services import decisions, git_service

    if label == "skip":
        return "", True, False
    relayed = (request.via or "").strip().lower() == "agent" or bool(request.relayed_by)
    by = (_relay_id(request.relayed_by) or "agent") if relayed else None
    quote = (_ANSWER_QUOTE.get() or [{}])[0] if relayed else {}
    # A relayed answer's words are the agent's account (review B1): the quote if it sent one, else its free text.
    words = request.answer or (quote.get("quote") if relayed else None)
    try:
        paths, _episode = await asyncio.to_thread(
            decisions.answer, settings.memory_path, path, dict(parsed.frontmatter), parsed.body,
            option_key=request.option_key, words=words, relayed_by=by, relay_episode=quote.get("episode"),
            session_id=_relay_id(request.session_id))
    except decisions.DecisionError as exc:
        raise HTTPException(400, str(exc)) from exc
    if quote.get("episode"):
        paths.append(private_store.rel(quote['episode']))
    message = git_service.build_commit_message(
        f"Inbox resolution (decision) {date.today().isoformat()}",
        [f"{p}: {'removed' if p.startswith('inbox/inbox-') else 'created'} (trigger: inbox/decision/resolved:{label})"
         for p in paths], authors=["user", *([by] if by else [])],
        sessions=[s for s in [_relay_id(request.session_id)] if s] or None)
    from api.services.chat_follow import commit

    await asyncio.to_thread(commit, settings.memory_path, message, paths, before=before)
    bank_index.invalidate(settings.memory_path)
    return "", False, True


# ---------- G198: an agent's proposed page edit ----------

PAGE_EDIT_STALE = ("The page changed since this edit was proposed, so it no longer applies: {why} Leave it as it "
                   "is, or ask the agent again.")


async def _resolve_page_edit(path, parsed, settings, label: str, before) -> tuple[str, bool, bool]:
    """``apply`` writes the agent's edit as it was proposed — planned again on the page as it is now, refused (409,
    nothing written) when it no longer applies — and commits the page and the retired item together, under the agent
    that wrote the words and the person who accepted them. ``dismiss`` retires the item and leaves the page.
    ``(entity_id, skipped, committed)``; this resolver commits its own answer."""
    import asyncio

    entity_id = str(parsed.frontmatter.get("entity_id", "") or "")
    if label == "skip":
        return entity_id, True, False
    if label not in ("apply", "dismiss"):
        raise HTTPException(400, f"A proposed edit takes optionKey 'apply' or 'dismiss'; got {label!r}.")
    await asyncio.to_thread(_answer_page_edit, path, dict(parsed.frontmatter), settings.memory_path, label, before)
    return entity_id, False, True


def _answer_page_edit(path: Path, fm: dict, memory_path: Path, label: str, before) -> None:
    from api.services import git_service, page_edits, page_lock, wrong_aliases

    day = date.today().isoformat()
    rel_item = f"inbox/{path.name}"
    kept = {"kept_subject": f"Uncommitted edit kept apart {day}", "kept_trigger": "inbox/kept-apart"}
    with page_lock.page_lock(memory_path):
        if label == "dismiss":
            path.unlink(missing_ok=True)
            lines, touched = [f"{rel_item}: removed (trigger: {page_edits.TRIGGER_DISMISS})"], [rel_item]
            if fm.get("origin") == wrong_aliases.ORIGIN:
                # The person keeps the alias Cicada proposed removing: remembered on the page, never proposed again.
                page = resolve_entity_file(memory_path, str(fm.get("entity_id") or ""))
                edit = fm.get("edit") if isinstance(fm.get("edit"), dict) else {}
                if page is not None and wrong_aliases.remember_kept(page, edit.get("remove_aliases")):
                    lines.append(f"entities/{page.name}: updated (trigger: {page_edits.TRIGGER_DISMISS})")
                    touched.append(f"entities/{page.name}")
            message = git_service.build_commit_message(
                f"Inbox resolution (page_edit) {day}", lines, authors=["user"])
            git_service.commit_touched_sync(memory_path, message, touched, before=before, **kept)
            return
        if fm.get("join"):
            # G227 follow-up: an agent's proposed merge or split, applied as proposed (`page_join`), its own commit.
            from api.services import page_join

            try:
                page_join.apply_proposal(memory_path, fm, rel_item=rel_item, trigger=page_edits.TRIGGER_APPLY,
                                         before=before)
            except page_join.JoinError as exc:
                raise HTTPException(409, PAGE_EDIT_STALE.format(why=str(exc))) from exc
            bank_index.invalidate(memory_path)
            return
        page = resolve_entity_file(memory_path, str(fm.get("entity_id") or ""))
        if page is None:
            raise HTTPException(409, PAGE_EDIT_STALE.format(why="the page is gone."))
        author = str(fm.get("proposed_by") or "agent")
        try:
            request = page_edits.request_from_dict(fm.get("edit"))
            reason = page_edits.clean_reason(fm.get("reason"))
            current = page_edits.read(page)
            outcome = page_edits.plan(current.frontmatter, current.body, request, author=author, day=day)
        except page_edits.EditError as exc:
            raise HTTPException(409, PAGE_EDIT_STALE.format(why=str(exc))) from exc
        page_edits.write(page, outcome)
        path.unlink(missing_ok=True)
        rel = f"entities/{page.name}"
        session = str(fm.get("session_id") or "").strip()
        message = git_service.build_commit_message(
            f"{page_edits.COMMIT_SUBJECT} {day}",
            page_edits.commit_lines(rel, page_edits.TRIGGER_APPLY, reason, fm.get("evidence"), accepted=True,
                                    extra=[f"{rel_item}: removed (trigger: {page_edits.TRIGGER_APPLY})"]),
            authors=[author, "user"], sessions=[session] if session else None)
        git_service.commit_touched_sync(memory_path, message, [rel, rel_item], before=before, **kept)
    bank_index.invalidate(memory_path)


def _release_answered(memory_path: Path, mention: str, target_id: str, settings, *,
                      subject_page: str = "", scope: list[str] | None = None) -> list[str]:
    """G209 (2026-10-27): the person answered that a held name IS ``target_id``. The claims Sleep held on that name's
    pending line — as its subject, or as another page's claim with it as the object — land now, on the page they named
    (`pending_store.answered`, `claim_pipeline.land_answered`), instead of waiting for the name to be mentioned again.
    The landed claims leave the line in the same write, so they are released once. Returns the manifest lines for
    every page written and for the store: they ride in the answer's own commit, so the answer's undo takes the claims
    back off and puts them back on the line. ``subject_page``: see `pending_store.answered` — an answer about a page
    never releases a line Sleep held against that page.

    ``scope`` (ruling 83, a which-one question about ONE conversation): only what that conversation said goes — the claims whose
    conversations are all inside it and the summary and key facts its rows say (`which_one_file`); the line keeps the rest."""
    from api.services import claim_pipeline, pending_store, which_one_file

    if not mention or not target_id:
        return []
    pending_store.clear_apart(memory_path, mention, target_id)   # G227: the person's join lifts their own "apart"
    # 2026-11-24 (ruling 74b follow-up): the line's own words ("Teodor Brandt, my old teammate from university") reach the
    # page too, not only its claims.
    prose = _land_held_prose(memory_path, mention, target_id, subject_page=subject_page, scope=scope)
    release = pending_store.answered(memory_path, mention, target_id, subject_page=subject_page)
    if release is not None and scope:
        inside = set(scope)
        bad = which_one_file.barred(pending_store.held_line(memory_path, mention), target_id, filings=False)
        release.claims = [c for c in release.claims
                          if (eps := which_one_file.claim_episodes(c.to_dict())) and eps <= inside and not eps & bad]
        release = release if release.claims else None
    else:
        # Ruling 83: whatever the person said "someone else" about for this page, or filed to another, is not lifted by a whole-line
        # answer to some other question: those claims stay held.
        release = which_one_file.allowed(memory_path, release)
    if release is None:
        return [f"{rel}: updated (trigger: inbox/merge_suggestion/resolved:merge)" for rel in prose]
    written, landed = claim_pipeline.land_answered(memory_path, release, settings)
    if pending_store.drop_released(memory_path, release.name, landed):
        written.append(pending_store.PENDING_STORE_FILE)
    written = [*prose, *[rel for rel in written if rel not in prose]]
    return [f"{rel}: updated (trigger: inbox/merge_suggestion/resolved:merge)" for rel in written]


def _land_held_prose(memory_path: Path, mention: str, target_id: str, *, subject_page: str = "",
                     scope: list[str] | None = None) -> list[str]:
    """The person's answer (or Sleep's settle, `inbox_tend`) said the held name IS ``target_id``: the line's summary, key
    facts, history, links and open questions go onto that page through the one page writer a promotion and every update
    use (`conflict_resolver.apply_changes`, the deterministic section merge — no model): additive on a page a person
    edited, never over a pinned passage, each item with the source rows the line kept (G118). ``untimed``: the page's last
    mention and silence clock stay (an older conversation is no mention today). The summary goes in as a Key Fact — a
    page that already has a Summary keeps it. Returns the paths written, ``[]`` when the line holds no prose."""
    from api.services import conflict_resolver, pending_store, section_provenance, which_one_file

    line = pending_store.held_line(memory_path, mention)
    if line is None or (subject_page and line.held_against == subject_page):
        return []
    if scope:
        # One conversation's answer (ruling 83): the summary, description and key facts every conversation of which is known (the
        # ones this answer files and the ones filed before) go to the page each conversation named, with that conversation's own
        # evidence; nothing that carries no conversation (a description, history, links, questions) moves, and the page is credited
        # with the conversations whose words landed and no other (`which_one_file.land_prose`).
        verdict = {**which_one_file.filed(line), **{e: target_id for e in scope}}
        return which_one_file.land_prose(memory_path, mention, verdict)
    if which_one_file.split(line, target_id):
        # Not a which-one question, but the line is split (a conversation was filed to another page, or answered "someone else"): the
        # words each known conversation said go where it was said and what carries no conversation stays held (`land_prose`).
        no = which_one_file.barred(line, target_id)
        return which_one_file.land_prose(memory_path, mention, {**which_one_file.filed(line),
                                                                **{e: target_id for e in line.episodes() if e not in no}})
    facts = [str(f) for f in [line.summary or line.description, *line.key_facts] if str(f or "").strip()]
    history = [e for e in line.history_entries if isinstance(e, dict) and str(e.get("event") or "").strip()]
    links = [d for d in line.links if isinstance(d, dict)]
    questions = [str(q) for q in line.open_questions if str(q).strip()]
    line_inputs, line_episodes = list(line.item_inputs), line.episodes()
    if not (facts or history or links or questions):
        return []
    path = Path(memory_path) / "entities" / f"{target_id}.md"
    if not path.is_file():
        return []
    entity = {"summary": "", "description": "", "key_facts": facts, "history_entries": history, "links": links,
              "open_questions": questions, "aliases": [], "tags": [], section_provenance.INPUTS: line_inputs}
    change = {"id": target_id, "action": "update", "entity": entity, "source_episodes": line_episodes,
              "untimed": True, "trigger": "inbox/held-prose"}
    before = path.read_bytes()
    conflict_resolver.apply_changes([change], Path(memory_path))
    return [f"entities/{target_id}.md"] if path.read_bytes() != before else []


def _keep_apart(settings, fm: dict, pages: list[str]) -> list[str] | None:
    """G227 (#546 review): "Another one" / "No, different" / dismiss on a question about a mention Sleep HELD keeps
    THAT mention apart — on its pending line, with the conversations it holds (`pending_store.mark_apart`) — never as a
    name→page rejection. The mention's slug is often a page's own id (the page it was held against), so a name-keyed
    pair kept every later mention of that page from joining it. Returns the manifest lines, or ``None`` for a question
    about a page (a page pair, a fold-page question, an older unflagged one), which keeps the page-pair rejection. A
    which-one question (`which_one`, ruling 83) is always about a mention, whoever raised it: Stage 2 marks only its own."""
    from api.services import pending_store, which_one
    from api.services.entity_resolver import HELD_MENTION_KEY

    if fm.get("fold_page") is True or not (fm.get(HELD_MENTION_KEY) is True or which_one.about_mention(fm)):
        return None
    mention = str(fm.get("entity_name") or fm.get("entity_mention") or "").strip()
    # Every conversation the question came from (a folded one's too, `which_one.episodes_of`), never only the first.
    episodes = which_one.episodes_of(fm)
    if pending_store.mark_apart(settings.memory_path, mention, pages, episodes):
        return [f"{pending_store.PENDING_STORE_FILE}: updated (trigger: inbox/merge_suggestion/rejected)"]
    return []   # nothing held under the name any more: a later mention is a new question, never a name-wide verdict


def reject_effects(settings, fm: dict, entity_id: str, other: str, pages: list[str], *, source: str = "") -> list[str]:
    """What the person's "No, different" on a merge question writes (the one writer; ruling 74b's undo uses it too): the
    held mention kept apart on its own pending line (`_keep_apart`), else the pair in `_merge_rejected.yaml` and any alias
    that names the other taken off (`uncross_aliases`). Returns the manifest lines; the caller removes the question."""
    from api.services import merge_rejections

    if (kept := _keep_apart(settings, fm, pages)) is not None:
        return kept
    merge_rejections.add_rejected(settings.memory_path, entity_id, other)
    # "Two people": an alias on either page that names the other is wrong, and leaves (`uncross_aliases`).
    crossed = merge_rejections.uncross_aliases(settings.memory_path, entity_id, other)
    trigger = f"source: {source}, " if source else ""
    return [f"{merge_rejections.FILE}: updated ({trigger}trigger: inbox/merge_suggestion/rejected)",
            *[f"{rel}: updated ({trigger}trigger: inbox/merge_suggestion/rejected)" for rel in crossed]]


async def _resolve_clarification(path, parsed, request, settings) -> tuple[str, bool, list[str]]:
    """Port of the clarifications.py logic (answer / dismiss / merge / reject / skip).

    Lifted verbatim — the source_date/_max_date chronology handling is already
    correct. Returns ``(entity_id, skipped, extra_lines)``; ``skipped``
    short-circuits the commit in :func:`resolve`.

    ``resolve`` is accepted as an alias for ``answer`` (G60 §2.1): the MCP tool
    and the app's ``QuestionView`` send one verb for *every* kind carrying a
    question object, so a clarification that grew a question must not 400. A
    ``option_key`` with no free text resolves to that option's label.
    """
    entity_mention = parsed.frontmatter.get("entity_name", "") or parsed.frontmatter.get(
        "entity_mention", ""
    )
    entity_id = parsed.frontmatter.get("entity_id", "") or sanitize_id(entity_mention)

    # G113 slice 3b — "these are NOT the same entity" is a verdict on the
    # *pair*, not a dismissal of the item: without this, deleting the file was
    # the whole effect, and the next Sleep's `_create_duplicate_clarification`
    # (or a dedup sweep) recreated the exact same question. Recording the pair
    # in `_merge_rejected.yaml` lets both producers skip it going forward
    # (R5). Checked before the rest of the dispatch chain and before
    # `source_episode`/`today` are computed — a reject never touches an entity
    # page, so none of that chronology bookkeeping is relevant here.
    if request.action == "reject":
        kind = str(parsed.frontmatter.get("kind", "") or "")
        if kind != "merge_suggestion":
            raise HTTPException(status_code=400, detail="reject is only valid on a merge_suggestion item")
        other = _opt_str(parsed.frontmatter.get("merge_target_hint")) or (
            sanitize_id(request.merge_target) if request.merge_target else ""
        )
        if not other:
            raise HTTPException(status_code=400, detail="reject needs a merge target (hint or mergeTarget)")
        from api.services import merge_rejections

        none = same_name_pick.is_another(request.option_key) and same_name_pick.applies(parsed.frontmatter)
        pages = same_name_pick.rejected_ids(parsed.frontmatter) if none else [other]
        from api.services import which_one_file

        # Ruling 83: "Someone else" on a question about ONE conversation is the answer for that conversation alone; the question
        # moves on to the next one open (or goes when none is), and the candidates stay candidates for every other conversation.
        if (moved := which_one_file.apart_scoped(settings.memory_path, path, parsed.frontmatter, pages)) is not None:
            return entity_id, False, moved
        lines = reject_effects(settings, parsed.frontmatter, entity_id, other, pages, source=path.stem)
        path.unlink()
        return entity_id, False, lines

    source_episode = str(parsed.frontmatter.get("source_episode", "") or "").strip()
    source_timestamp = str(
        parsed.frontmatter.get("source_episode_timestamp", "") or ""
    ).strip()
    clar_created = str(parsed.frontmatter.get("created_date", "") or "").strip()
    today = str(date.today())
    source_date = (
        _extract_date(source_timestamp) or _extract_date(clar_created) or today
    )

    action = request.action
    answer_text = (request.answer or "").strip()
    if action == "resolve":
        option_key = (request.option_key or "").strip()
        if not answer_text and option_key:
            chosen = next(
                (
                    o
                    for o in inbox_questions.normalize_options(
                        parsed.frontmatter.get("options")
                    )
                    if str(o.get("key")) == option_key
                ),
                None,
            )
            if chosen is not None:
                answer_text = str(chosen.get("label") or "").strip()
        action = "answer"

    if action == "answer":
        if not answer_text:
            raise HTTPException(400, "answer is required when action is 'answer'")

        entity_path = settings.memory_path / "entities" / f"{entity_id}.md"
        if entity_path.exists():
            entity = markdown_parser.parse(entity_path)
            if source_episode:
                episodes = list(entity.frontmatter.get("source_episodes", []) or [])
                if source_episode not in episodes:
                    episodes.append(source_episode)
                entity.frontmatter["source_episodes"] = episodes
            existing_last = str(
                entity.frontmatter.get("last_referenced", "") or ""
            ).strip()
            entity.frontmatter["last_referenced"] = (
                _max_date(existing_last, source_date) or today
            )
            entity.frontmatter["version"] = (
                int(entity.frontmatter.get("version", 1) or 1) + 1
            )
            # G113 slice 3c: a clarification answer used to land as prose
            # only — invisible to the claim layer, so nothing downstream
            # (conflict detection, decay, `GET /entities/{id}`'s claims) ever
            # saw it. Write a `user_stated` claim alongside the prose,
            # mirroring `_resolve_conflict`'s free-text branch exactly
            # (same field list, same `_owner_observer` portability rail —
            # G115 R7, no owner name hardcoded here).
            predicate = _opt_str(parsed.frontmatter.get("predicate")) or "description"
            from api.services.claims import (
                Claim,
                MalformedClaimsBlockError,
                parse_claims,
                strip_claims_block,
                write_claims,
            )

            try:
                claims = parse_claims(entity.body, strict=True)
            except MalformedClaimsBlockError:
                claims = None
            if claims is not None:
                # The raw body has the ```claims fence at the very end;
                # `entity.body.rstrip() + answer_text` would leave the new
                # prose trailing AFTER the machine layer. Strip the fence for
                # the prose append, then let `write_claims` put the
                # (re-rendered) block back where it belongs.
                prose = strip_claims_block(entity.body)
                body = f"{prose}\n\n{answer_text}" if prose else answer_text
                claims.append(Claim(
                    id=_user_claim_id(entity_id, predicate, answer_text, today),
                    text=predicates.predicate_phrase(
                        predicate, entity.frontmatter.get("name", entity_id), answer_text
                    ),
                    subject=entity_id, predicate=predicate, object=answer_text, object_kind="literal",
                    observer=_owner_observer(settings, settings.memory_path), source_trust="user_stated",
                    origin=inbox_actor.claim_origin(), authored_by=inbox_actor.claim_author(), confidence=0.95,
                    valid_from=said_on(today), recorded_at=today,
                    evidence=_quote_spans(settings.memory_path),
                ))
                body = write_claims(body, claims)
            else:
                # A corrupt claims block: leave it byte-identical (never
                # silently discard content this module cannot parse) and just
                # append the prose, exactly as before this task — a claim
                # write never blocks the user's answer.
                body = entity.body.rstrip() + f"\n\n{answer_text}"
            markdown_parser.write(entity_path, entity.frontmatter, body)
        else:
            entity_type = entity_types.in_set(str(
                parsed.frontmatter.get("suggested_classification", "concept")
            ).split(" ")[0])
            frontmatter = {
                "name": entity_mention,
                "type": entity_type,
                "status": "active",
                "confidence": parsed.frontmatter.get("suggested_confidence", 0.5),
                "created": source_date,
                "last_referenced": source_date,
                **decay_policy.frontmatter_fields(
                    decay_policy.default_class_for(entity_type)
                ),
                "source_episodes": [source_episode] if source_episode else [],
                "tags": [],
                "related": [],
                "version": 1,
            }
            markdown_parser.write(entity_path, frontmatter, answer_text)
        path.unlink()

    elif action == "dismiss":
        other = _opt_str(parsed.frontmatter.get("merge_target_hint"))
        if str(parsed.frontmatter.get("kind") or "") == "merge_suggestion" and other:
            # Dismissing "Is A the same as B?" is "stop asking": the pair is remembered like a reject, or the next
            # Sleep raises the same question again (G209 W1, a held name re-read from the pending store).
            from api.services import merge_rejections, which_one_file

            if (moved := which_one_file.apart_scoped(settings.memory_path, path, parsed.frontmatter, [other])) is not None:
                return entity_id, False, moved   # about one conversation: its answer alone (ruling 83), the question moves on
            if (kept := _keep_apart(settings, parsed.frontmatter, [other])) is not None:
                path.unlink()
                return entity_id, False, kept
            merge_rejections.add_rejected(settings.memory_path, entity_id, other)
            path.unlink()
            return entity_id, False, [f"{merge_rejections.FILE}: updated (source: {path.stem}, "
                                      "trigger: inbox/merge_suggestion/dismissed)"]
        path.unlink()

    elif action == "merge" and request.merge_target:
        # Tolerant lookup: merge_target may arrive as a slug or a display name.
        # ``merge_target`` is always the existing entity that holds the real data
        # (frontmatter/body/history); it is the merge data SOURCE regardless of
        # direction.
        target_path = resolve_entity_file(settings.memory_path, request.merge_target)
        if target_path is None:
            raise HTTPException(
                404, f"Merge target '{request.merge_target}' not found"
            )

        target = markdown_parser.parse(target_path)
        mention = (
            str(
                parsed.frontmatter.get("entity_name", "")
                or parsed.frontmatter.get("entity_mention", "")
                or ""
            ).strip()
            or entity_mention
        )

        # #1 merge direction. The survivor is the id/name the user wants to KEEP.
        # Default (absent) -> the existing target survives (legacy behavior). When
        # it names the cleaner mention instead, the surviving file is renamed to
        # the survivor's cleaner slug.
        survivor = (request.merge_survivor or "").strip() or request.merge_target
        survivor_slug = sanitize_id(survivor)
        # Decide rename by resolved *file identity*, not raw-slug strings. Live
        # entity stems don't all round-trip through ``sanitize_id`` (e.g.
        # ``atlético-de-madrid``), so a survivor naming the existing target by
        # its display name would otherwise spuriously take the rename branch and
        # orphan the on-disk file's blame/history. If the survivor resolves to
        # the target's own file, it's a "keep existing" merge — never a rename.
        survivor_file = resolve_entity_file(settings.memory_path, survivor)
        rename = survivor_file is None or survivor_file != target_path

        # Ruling 83: a pick on a question about ONE conversation files that conversation's words only (the reader narrowed the
        # question, `which_one_file`), and so does any answer once part of the line was filed to another page; Sleep's own settle
        # files only what its evidence covers, else it is left for the person. The page is credited with exactly those
        # conversations: never one the question merely listed.
        from api.services import pending_store as _line_store, which_one as _w1, which_one_file

        scope: list[str] = []
        if str(parsed.frontmatter.get("detected") or "") == _w1.DETECTED:
            asked = which_one_file.scope_for(
                parsed.frontmatter, _line_store.held_line(settings.memory_path, mention), target_path.stem,
                which_one_file.covered_by(inbox_actor.current()) if inbox_actor.is_sleep() else None)
            if asked is None:
                raise HTTPException(409, "Sleep does not settle this: it is about one conversation its reading does not cover.")
            scope = asked
        if source_episode:
            from api.services import which_one as _which_one

            episodes = list(target.frontmatter.get("source_episodes", []) or [])
            # A folded question's conversations too. A scoped answer credits nothing here: the page is credited with exactly the
            # conversations whose words landed on it, by the landing itself (a claim's own, a prose row's), never one that only
            # the question listed (`which_one_file`).
            credited = [] if scope else [source_episode, *_which_one.episodes_of(parsed.frontmatter)]
            for ep in dict.fromkeys(credited):
                if ep not in episodes:
                    episodes.append(ep)
            target.frontmatter["source_episodes"] = episodes

        existing_last = str(
            target.frontmatter.get("last_referenced", "") or ""
        ).strip()
        target.frontmatter["last_referenced"] = (
            _max_date(existing_last, source_date) or today
        )
        target.frontmatter["version"] = (
            int(target.frontmatter.get("version", 1) or 1) + 1
        )

        from api.services.claims import MalformedClaimsBlockError, parse_claims
        from api.services.entity_merge import append_note, merge_entities, rename_references

        try:
            # Strict, before anything moves: a corrupt fence aborts the merge
            # rather than being rewritten as "no claims" (audit 2026-10-05 P1-1).
            parse_claims(target.body, strict=True)
        except MalformedClaimsBlockError as exc:
            raise HTTPException(409, f"'{target_path.stem}' has an unreadable claims block; repair it before merging ({exc})")

        # G209: is this a question about the mention Sleep HELD (Stage 2 marks those, `HELD_MENTION_KEY`), or about a
        # page? Its entity id may be both — the held mention's slug is the id of the page it was held against. A page
        # question never releases a line held against that page, and Sleep's settle never folds the page a held
        # mention shares its id with: who that page is takes the person's answer about the page.
        from api.services import pending_store as _store
        from api.services.entity_resolver import HELD_MENTION_KEY

        # A "Is A the same as B?" between two PAGES (`person_duplicates`, `detected: person_duplicate`, 2026-11-24) is a
        # page question like a flagged one: until now it carried no flag, so a recent one was read as about a held mention
        # and neither Sleep's join of it (ruling 74, 74c: refused, "the fold is the person's call") nor the person's own
        # yes folded the page.
        fold_flag = (parsed.frontmatter.get("fold_page") is True
                     or str(parsed.frontmatter.get("detected") or "") == "person_duplicate")
        subject_file = resolve_entity_file(settings.memory_path, entity_id) if entity_id else None
        from api.services import which_one

        about_mention = (parsed.frontmatter.get(HELD_MENTION_KEY) is True or which_one.about_mention(
            parsed.frontmatter)) and not fold_flag
        # Ruling 83: a pick of one page among several the name could be is an answer about THIS mention in THIS
        # conversation. The name is not made the page's alias and the page keeps no "the person said" note for it (Stage 2
        # reads both as the person's word that the name is that page, and would join every later mention there with no
        # look at its own conversation).
        a_pick = str(parsed.frontmatter.get("detected") or "") == which_one.DETECTED
        subject_page = subject_file.stem if subject_file is not None and not about_mention else ""
        unflagged_recent = (not fold_flag
                            and str(parsed.frontmatter.get("created_date") or "")[:10] >= UNFLAGGED_FOLD_CUTOFF)
        held_here = about_mention or unflagged_recent or (
            subject_file is not None and _store.held_against(settings.memory_path, mention) == subject_file.stem)
        if (inbox_actor.folds_pages() and held_here and not fold_flag and subject_file is not None
                and not subject_file.samefile(target_path)):
            # Sleep's "same" would fold that page, and the fold is refused: settling without it would close the
            # duplicate question with both pages left, so the person never sees it again. Sleep does not settle it —
            # nothing written, the question left pending for the person (`inbox_tend.apply`).
            raise HTTPException(409, "Sleep does not settle this: the fold is the person's call.")

        if not rename:
            # Survivor == existing target: absorb the mention into the target.
            from api.services import pending_store, person_leads

            note = "\n\n" + person_leads.answered_note(mention)
            new_body = target.body if a_pick else append_note(target.body, note)
            pageless = bool(mention) and (not entity_id or resolve_entity_file(settings.memory_path, entity_id) is None)
            if pageless:
                # G209: a name still below the promotion bar has no page to fold. The answer makes it one of the target's
                # names, and Stage 2 reads the note above as the person's own verdict, so the name lands here from now
                # on instead of being asked about again.
                names = [str(a) for a in target.frontmatter.get("aliases") or [] if str(a).strip()]
                own = str(target.frontmatter.get("name") or "")
                if (not a_pick and mention.lower() != own.lower() and all(a.lower() != mention.lower() for a in names)
                        and alias_policy.admits(mention)):
                    target.frontmatter["aliases"] = [*names, mention]
            inbox_actor.stamp_page(target.frontmatter, "merge", ref=mention)   # G118 slice 4: Sleep's "same", and why
            markdown_parser.write(target_path, target.frontmatter, new_body)
            # G209: what Sleep held on the name's pending line lands on the page the person named, in this same write.
            released = _release_answered(settings.memory_path, mention, target_path.stem, settings,
                                         subject_page=subject_page, scope=scope)
            # Its pending line leaves the store; a line still holding claims (one whose page is gone) stays until
            # Stage 2 resolves the name and Stage 5.56 writes them (`pending_store.take`).
            taken = pageless and not scope and pending_store.take(settings.memory_path, mention)[1]
            store_line = f"{pending_store.PENDING_STORE_FILE}: updated (trigger: inbox/merge_suggestion/resolved:merge)"
            store_lines = [*released, *([store_line] if taken and store_line not in released else [])]
            if not inbox_actor.is_sleep() and not a_pick and not scope:
                # G274: the person's "same" is kept where their "different" is, so no rewrite of the page forgets it.
                from api.services import merge_rejections

                if merge_rejections.add_same(settings.memory_path, mention, target_path.stem):
                    store_lines.append(f"{merge_rejections.FILE}: updated (trigger: inbox/merge_suggestion/resolved:merge)")
            # A question asked about a PAGE (a placeholder person named in the inbox, `role_people.answer_name`,
            # flagged `fold_page`) folds that page into the target through the one merge primitive — its claims,
            # sources and references follow. Any other item was asked about a mention: a page promoted under that
            # slug since is not what the person answered about, so it is left alone (the note above, as before).
            mention_path = (subject_file
                            if entity_id and (fold_flag or (inbox_actor.folds_pages() and not held_here)) else None)
            if mention_path is not None and not mention_path.samefile(target_path):
                try:
                    merged = merge_entities(settings.memory_path, loser_id=mention_path.stem,
                                            winner_id=target_path.stem)
                except MalformedClaimsBlockError as exc:
                    raise HTTPException(
                        409, f"'{mention_path.stem}' has an unreadable claims block; repair it before merging ({exc})")
                path.unlink(missing_ok=True)  # the merge closed it too (`merge_closes`)
                return target_path.stem, False, [*_merge_manifest(merged["paths"],
                                                                  removed=f"entities/{mention_path.stem}.md"),
                                                 *store_lines]
            if scope:
                # What the line now holds is the answer's own to settle: a line left with nothing is released, and while other
                # conversations are still open the question goes on, about the next one, under a NEW id (an older app keeps the
                # answered id hidden): the new file and the old one's removal ride this commit (`which_one_file.after_tap`).
                more = which_one_file.after_tap(settings.memory_path, path, mention, scope, target_path.stem)
                store_lines = [*store_lines, *([store_line] if store_line not in store_lines else [])]
                if more is not None:
                    return target_path.stem, False, [*store_lines, *more]
            path.unlink(missing_ok=True)
            return target_path.stem, False, store_lines
        else:
            # Survivor == the cleaner mention: keep the cleaner name/id.
            survivor_path = target_path.parent / f"{survivor_slug}.md"
            target_name = target.frontmatter.get("name")
            target.frontmatter["name"] = survivor
            note = (
                f"\n\n_Merged '{target_path.stem}' into this entity "
                f"(kept the cleaner name '{survivor}')._"
            )

            if survivor_path.exists() and not survivor_path.samefile(target_path):
                # A file already lives at the survivor slug — fold the target
                # into it through the one merge primitive, never overwrite:
                # its prose, its claims with their provenance and history, and
                # every reference elsewhere follow (audit 2026-10-05 P1-1 — this
                # branch used to keep a note and the episode list and delete
                # the rest). Then the mention's own episode and date.
                try:
                    merged = merge_entities(settings.memory_path, loser_id=target_path.stem,
                                            winner_id=survivor_path.stem)
                except MalformedClaimsBlockError as exc:
                    raise HTTPException(
                        409, f"'{survivor_path.stem}' has an unreadable claims block; repair it before merging ({exc})")
                existing = markdown_parser.parse(survivor_path)
                eps = list(existing.frontmatter.get("source_episodes", []) or [])
                from api.services import which_one as _which_one

                for ep in dict.fromkeys([source_episode, *_which_one.episodes_of(parsed.frontmatter)]):
                    if ep and ep not in eps:
                        eps.append(ep)
                if eps:
                    existing.frontmatter["source_episodes"] = eps
                ex_last = str(
                    existing.frontmatter.get("last_referenced", "") or ""
                ).strip()
                existing.frontmatter["last_referenced"] = (
                    _max_date(ex_last, target.frontmatter.get("last_referenced"))
                    or today
                )
                existing.frontmatter["version"] = (
                    int(existing.frontmatter.get("version", 1) or 1) + 1
                )
                merged_body = append_note(existing.body, note)
                markdown_parser.write(
                    survivor_path, existing.frontmatter, merged_body
                )
                merge_lines = _merge_manifest(merged["paths"], removed=f"entities/{target_path.stem}.md")
            else:
                # Rename the source target file to the survivor's cleaner slug.
                # Its claims, its edges and every other page's references move
                # with it — the old id stops existing, like a merge's loser.
                old_id, old_name = target_path.stem, str(target_name or target_path.stem)
                markdown_parser.write(target_path, target.frontmatter, append_note(target.body, note))
                await _git_move(settings.memory_path, target_path, survivor_path)
                renamed = rename_references(settings.memory_path, old_id, old_name, survivor_path.stem, survivor)
                merge_lines = _merge_manifest([f"entities/{old_id}.md", *renamed],
                                              removed=f"entities/{old_id}.md")
                # G209: the page the person named now lives under the mention's own name; a held line lands there.
                merge_lines += _release_answered(settings.memory_path, mention, survivor_path.stem, settings,
                                                 subject_page=subject_page)

            path.unlink(missing_ok=True)
            entity_id = survivor_slug
            return entity_id, False, merge_lines

    elif action == "skip":
        return entity_id, True, []

    else:
        raise HTTPException(400, f"Unknown action: {request.action}")

    return entity_id, False, []
