"""Stage 3: Conflict Resolution & Temporal Decay."""

import asyncio
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from loguru import logger
from tqdm import tqdm

from api.config import Settings
from api.models.schemas import DecayClass
from api.services import (
    bank_index, training_record,
    alias_policy, decay_held, decay_policy, decay_tuning, decision_why, engine_errors, entity_article, entity_body, entity_types,
    episode_time, fact_fold, fact_policy, fact_sources, json_parse, link_names, markdown_parser, page_edits, project_birth,
    lazy_articles, prose_owed, role_people, run_finish, section_provenance, source_dates, writer_tier, wrong_aliases,
)
from api.services.providers import resolve_llm_fn


def _litellm():
    """litellm, imported when a model is first called, never at import time.

    The import costs ~0.8-1.5 s, and this module sits under every reader that touches the inbox
    (``inbox_generator`` -> ``inbox_service`` -> ``search_service`` -> ``mcp_tools``): a fresh process's
    first recall paid for a library no read uses. ``conflict_resolver.litellm`` still names the module
    (:func:`__getattr__`), so patching ``conflict_resolver.litellm.acompletion`` patches what every call
    here reads."""
    from api.services import price_supplement

    return price_supplement.load_litellm()


def __getattr__(name: str):
    if name == "litellm":
        return _litellm()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# Confidence floor a settled entity is restored to when it is mentioned again
# (G66 §1.6; since the read-on-time ruling, 2026-10-16, whatever its status —
# a decaying or archived page also becomes active) — high enough to clear
# `decay_nudge_threshold` (0.4) and `archive_threshold` (0.2) with room to
# spare, low enough that a single passing mention doesn't outrank a
# well-established belief.
RECOVERY_CONFIDENCE = 0.6

# G85 §2 / Wave-1 1.8: a single decay pass never charges more than one
# week's worth of decay, regardless of how many days have actually elapsed
# since the baseline. `decay_rate` is defined per-week, so a week is the
# natural unit. This is a safety rail INDEPENDENT of the one-shot
# `decayed_through` backfill migration (`decay_migration.py`) — a future gap
# (a paused schedule, a laptop off for a month, an engine outage) must
# degrade gracefully over several cycles instead of charging the whole gap
# as if it were user disinterest in one cliff. The watermark advances by
# only the CAPPED amount, so the remaining "debt" persists and gets worked
# off on subsequent cycles rather than being silently dropped.
MAX_DECAY_DAYS_PER_CYCLE = 7


async def resolve_and_prune(
    resolved: list[dict],
    existing: list[dict],
    settings: Settings,
    *,
    now: datetime | None = None,
    tuning: dict[str, float] | None = None,
    decay: bool = True,
    cancel_check=None,
    progress_callback=None,
    fact_judge=None,
    prose: str = "all",
    finish: "run_finish.Slice | None" = None,
) -> list[dict]:
    """Apply conflict resolution and temporal decay to all entities.

    ``prose`` (cost lever 1, `prose_owed`): when the article writer is called. ``"all"`` (a plain cycle, a drain's
    finishing pass) writes this batch's pages and every page still owed its prose from earlier batches or an earlier
    run; ``"defer"`` (a drain's batch on the person's model) gives a page the writer would be called for the
    deterministic merge instead and stamps it owed, unless the Writer's light tier writes it now; ``"own"`` (a batch
    on the lighter model) writes this batch's pages and leaves the owed ones to a pass on the person's model.

    ``finish`` (`run_finish`, behind ``sleep_finish_once``): this call is one slice of a run's finishing pass, and takes the
    pages it names there. With the switch on, a ``"defer"`` batch leaves every page's text and its check for repeated facts
    to that pass, whichever way the page's text is written.

    ``fact_judge`` (G148, `fact_fold`): Sleep's small judge as ``prompt -> dict`` (`fact_fold.judge_for`). A page whose
    update brings a fact no bullet equals or extends gets one call (and one check) asking which bullet already says it
    in full; what a code check confirms is not added again. ``None`` makes no call and the page merges as before.

    The write calls (article or synthesis), the long, paid part of this stage, overlap across pages, at most
    ``agent_max_concurrency`` calls at once (1 is one call after another; a plan engine is further held to the same
    number process-wide by the provider permit); every result is applied in the pages' order once all are in, so
    ``changes`` does not depend on the concurrency (``_overlap_pages``). An engine error stops new calls, waits out
    the ones in flight and is raised as it was (the earliest write's). No question is raised here (G98, 2026-12-06):
    a disagreement about a fact is the claim layer's, on its claims.

    ``cancel_check`` (Sleep page v5, a pause must be able to land here): polled before
    each call starts. Once it says stop, no further page is asked about, the
    pages in flight finish, and the partial ``changes`` come back for the caller to
    discard, as Stage 2 does; nothing is on disk before Stage 5.
    ``progress_callback(done, total)`` counts the pages to update, fixed when the stage
    starts; ``done`` grows as pages finish.

    ``decay``: ``False`` skips the unreferenced-entity decay loop only — a drain
    (``sleep_drain``) charges decay once, in the batch that empties its queue,
    where a plain cycle charges it every time (TODO ruling 1). The
    ``learned_on`` stamp on created and referenced pages stays either way; with
    ``decay`` they also carry the ``settle`` directive ``apply_changes`` charges.

    ``now``: decay reference time; defaults to ``datetime.now()``. Mirrors
    ``claim_reconciler.reconcile_stage3``'s ``now_date`` — injectable so a test
    can simulate elapsed time without monkeypatching the stdlib clock.

    ``tuning``: the per-type pace (G147, ``{type: multiplier}``); ``None``
    reads the bank's ``_decay_tuning.yaml`` (``decay_tuning.load``), so a test
    can inject a pace without writing the file.
    """
    changes: list[dict] = list(resolved)
    # A link in new text is written under the page's own name (`link_names`): before any call reads the text, so the
    # article writer and the fact union all see one spelling of one page.
    # On a worker thread, like everything here that grows with the bank or with one page (2026-12-11, G238).
    def _own_names():
        names = link_names.Names(existing)
        return names, link_names.rewrite_changes(resolved, names)

    names, linked = await asyncio.to_thread(_own_names)
    if linked:
        logger.info(f"Stage 3: {linked} link(s) in new text written under the page's own name")
    # G194 A1: the day the synthesis prompt calls today — the decay pass's reference day below.
    cycle_day = (now or datetime.now()).date().isoformat()

    # IDs of entities referenced in this cycle
    referenced_ids = {r["id"] for r in resolved}

    # Synthesize updates on update branches
    existing_by_id = {e["id"]: e for e in existing}
    update_changes = [c for c in resolved if c.get("action") == "update"]
    once = run_finish.on(settings) and prose == prose_owed.DEFER
    if once:
        # Checked once, when the run finishes. A page a person edited is checked now, as ever: nothing Sleep wrote on it
        # is taken off it later.
        for change in update_changes:
            page = existing_by_id.get(change["id"])
            if page is not None and not _edited_page(page):
                change[run_finish.REPEATS_KEY] = True
    if fact_judge is not None:
        await _fold_facts([c for c in update_changes if not c.get(run_finish.REPEATS_KEY)], existing_by_id, fact_judge,
                          settings, names, cancel_check=cancel_check)
    # None of the per-page decisions calls a model, and one of them can be seconds of work: building the article
    # writer's inputs for a hub page parses its whole record (8.4 s for a page of ~9,000 claims, measured 2026-11-26).
    # They run on a worker thread, one at a time and in order, so the event loop keeps answering (G238).
    context = (await asyncio.to_thread(_article_context, existing, settings, cycle_day)
               if getattr(settings, "page_articles_enabled", False) else None)

    def _create_jobs() -> list[dict]:
        # A new page with enough to say gets its article as it is created (`_create_job`), not a mention later.
        return [job for job in (_create_job(c, context) for c in resolved if c.get("action") == "create")
                if job is not None]

    create_jobs = await asyncio.to_thread(_create_jobs) if context is not None else []
    progress = tqdm(
        total=len(update_changes) + len(create_jobs),
        desc="Stage 3: synth",
        unit="ent",
        file=sys.stderr,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]",
        leave=True,
        disable=len(update_changes) == 0,
    )
    owed_changes: list[dict] = []
    # G256 step 3 (ruling 70 amended 2026-12-09): an article waits for a read. ``None``: nothing waits (lazy off, articles off, or the
    # read counter off for this bank).
    night = date.fromisoformat(cycle_day)
    reads = (await asyncio.to_thread(lazy_articles.live_reads, getattr(settings, "memory_path", None), night)
             if context is not None and getattr(settings, "page_articles_lazy", False) else None)
    owed_waiting: list[str] = []
    if prose == prose_owed.ALL:
        # Every page an earlier batch (or run) left owed its prose gets its one write now: with this batch's own
        # update when it has one, else a change of its own that carries nothing new (`action: prose`).
        updating = {c["id"]: c for c in update_changes}
        for page in existing:
            repeats = finish is not None and fact_judge is not None and bool(run_finish.repeats(page.get("frontmatter")))
            if not prose_owed.owed(page.get("frontmatter")) and not repeats:
                continue
            text_now = prose_owed.owed(page.get("frontmatter")) and not lazy_articles.waits(page["id"], reads, night)
            if finish is not None and page["id"] not in referenced_ids:
                if (text_now or repeats) and finish.take(page["id"]):
                    owed_changes.append({"id": page["id"], "action": "prose", "entity": {}, "source_episode": "",
                                         "trigger": "sleep/prose", "learned_on": cycle_day,
                                         **({"prose_owed_write": True} if text_now else {}),
                                         **({run_finish.REPEATS_KEY: True} if repeats else {})})
                    continue
                if text_now or repeats:
                    continue   # the next slice's, or taken already this run
            if lazy_articles.waits(page["id"], reads, night):
                # Still unread: it stays owed, stamp and all, with no call (an update this batch merges and extends it).
                if page["id"] not in referenced_ids:
                    owed_waiting.append(page["id"])
                continue
            if page["id"] in updating:
                updating[page["id"]]["prose_owed_write"] = True
            elif page["id"] not in referenced_ids:
                owed_changes.append({"id": page["id"], "action": "prose", "entity": {}, "source_episode": "",
                                     "trigger": "sleep/prose", "prose_owed_write": True,
                                     "learned_on": cycle_day})
    rereads = 0
    total_pages = len(update_changes) + len(create_jobs) + len(owed_changes)
    if progress_callback is not None:
        progress_callback(0, total_pages)
    # The per-page decisions that need no model call run first, in order: whether the page is asked about at
    # all and with what. Only the calls overlap (`_overlap_pages`); every result is applied below in this order.
    jobs: list[dict] = list(create_jobs)
    checking = [c for c in owed_changes if c.get(run_finish.REPEATS_KEY)]
    if checking:
        # Before any page's text is written from its facts, as a batch's own check is.
        await _fold_owed(checking, existing_by_id, fact_judge, settings, names, finish, cancel_check=cancel_check)
    if finish is not None:
        for change in owed_changes:
            if change.get("prose_owed_write") and not change.get(run_finish.REPEATS_KEY):
                finish.text_or_later(change)
        # A page this slice had no calls left for is not written at all: the next slice takes it.
        owed_changes = [c for c in owed_changes if c.get("prose_owed_write") or "repeats_left" in c]
        total_pages = len(update_changes) + len(create_jobs) + len(owed_changes)
    for change in [*update_changes, *(c for c in owed_changes if c.get("prose_owed_write"))]:
        job = await asyncio.to_thread(_page_job, change, existing_by_id, settings, context)
        if job == "reread":
            rereads += 1
        elif job is not None:
            jobs.append(job)
    # An owed page that gets no write after all (edited by hand since, its articles switched off): owed no more.
    asked = {id(job["change"]) for job in jobs}
    changes.extend(c for c in owed_changes if id(c) not in asked)

    # Ruling 85a: the Writer's light tier writes a page only saves touched on the light model, checked by code and
    # redone on the main model when it fails (`writer_tier.Live`). With it off, a night the person armed measures it in
    # shadow instead: the main model's write is the page's, the light one is checked and thrown away.
    live = writer_tier.Live.start(settings, existing_by_id, existing)
    shadow = None if live is not None else writer_tier.Shadow.start(settings, existing_by_id, existing)
    for tiering in (live, shadow):
        if tiering is not None:
            tiering.note(resolved, _change_source_episodes)
    deferred = 0

    def owes(job: dict) -> bool:
        if job.get("article"):
            return prose == prose_owed.DEFER and not _light_now(live, job)
        if not run_finish.on(settings) or finish is not None or job["change"].get("action") != "update":
            return False
        page = existing_by_id.get(job["change"]["id"]) or {}
        if prose != prose_owed.ALL and prose_owed.owed(page.get("frontmatter")):
            return True   # it waits for the run's whole say already: a write from this batch alone would lose the rest
        return prose == prose_owed.DEFER and not _light_now(live, job)

    if prose != prose_owed.ALL and jobs:
        kept = []
        for job in jobs:
            if owes(job):
                # Written once, in the drain's finishing pass: the merge keeps all it says until then.
                job["change"][prose_owed.KEY] = {"days": list(job.get("change_days") or []),
                                                 **({"dated": True} if run_finish.on(settings) else {})}
                deferred += 1
            else:
                kept.append(job)
        jobs = kept
    # The Writer shadow (`lazy_articles`): the pages the Writer would be called for, and which a "write only when read"
    # rule skips. Ids only, outside the bank. Logged before the live rule drops any, so its seven nights keep
    # measuring how often a page that waited is read soon after.
    shadowed = jobs + [{"change": {"id": pid, "action": "update"}, "article": True} for pid in owed_waiting]
    if shadowed:
        await asyncio.to_thread(lazy_articles.log_night, getattr(settings, "memory_path", None), shadowed,
                                night=night)
    if reads is not None and jobs:
        kept = []
        for job in jobs:
            if job.get("article") and lazy_articles.waits(str(job["change"]["id"]), reads, night):
                # The merge keeps all it says now; the lead and Article are written once someone reads the page.
                job["change"].pop("prose_owed_write", None)
                job["change"][prose_owed.KEY] = {"days": list(job.get("change_days") or []), "waits": True}
            else:
                kept.append(job)
        jobs = kept
    finished = total_pages - len(jobs)
    progress.update(finished)
    if progress_callback is not None and finished:
        progress_callback(finished, total_pages)

    def _page_done() -> None:
        nonlocal finished
        finished += 1
        progress.update(1)
        if progress_callback is not None:
            progress_callback(finished, total_pages)

    concurrency = max(1, int(getattr(settings, "agent_max_concurrency", 1) or 1))

    async def write(job: dict):
        if live is not None:
            synthesized = await live.write(
                job, sources=_change_source_episodes(job["change"]),
                write_main=lambda: _decide_page(job, settings, cycle_day),
                write_light=lambda light: _decide_page(job, light, cycle_day, stage=writer_tier.STAGE),
                compose=lambda result: _composed(job, result, existing_by_id))
        else:
            synthesized = await _decide_page(job, settings, cycle_day)
        if shadow is not None and not job.get("no_rewrite") and not (cancel_check is not None and cancel_check()):
            await shadow.compare(
                job, synthesized, sources=_change_source_episodes(job["change"]),
                write_light=lambda light: _decide_page(job, light, cycle_day, stage=writer_tier.STAGE),
                compose=lambda result: _composed(job, result, existing_by_id))
        _page_done()
        return synthesized

    decided = await _overlap_pages(jobs, write, concurrency=concurrency, cancel_check=cancel_check)
    for tiering in (live, shadow):
        if tiering is not None:
            tiering.close()
    # G98 (2026-12-06): no question is raised from comparing a page's prose with an update's summary. Two descriptions
    # of one page are not two facts: a state that moved on is the newer one (the writer keeps the older in the
    # history), two facets are both kept, and a description about a different thing is a join error, not a choice.
    # Their options were labels the model coined, carrying no claim, so neither the person's answer nor Sleep's tend
    # could tie them to the record, and they only piled up (293 of 360 open conflicts on the owner's bank). A real
    # disagreement about a fact is raised by the claim layer, on the claims themselves (`claim_reconciler`).
    for index, job in enumerate(jobs):
        if index not in decided:
            continue  # a cancel stopped before this page; the caller discards the partial result
        change, synthesized = job["change"], decided[index]
        change["prose_attempted"] = True   # owed no more, whatever the answer: a write that failed is not retried
        if change.get("action") == "prose":
            changes.append(change)
        if finish is not None and not synthesized:
            change["prose_failed"] = True   # a whole run's text rests on this call: tried once more, by the next run
        if isinstance(synthesized, dict):
            change["article"] = synthesized   # the article writer's lead and sections (`entity_article.payload`)
        elif synthesized:
            change["synthesized_body"] = synthesized
            if job["section_aware"]:
                change['section_aware_synthesis'] = True

    progress.close()
    if deferred:
        logger.info(f"Stage 3: {deferred} page(s) merged now and written once when the run finishes")
    if owed_changes:
        logger.info(f"Stage 3: {len(owed_changes)} page(s) owed their prose from earlier batches")
    if rereads:
        logger.info(f"Stage 3: {rereads} page(s) re-read from conversations they already credit, saying nothing new "
                    "about what they are, merged without a call")
    if progress_callback is not None and not (cancel_check is not None and cancel_check()):
        progress_callback(total_pages, total_pages)

    # Temporal decay for unreferenced entities (G147). The weekly rate is
    # `decay_policy.effective`: the class's (or explicit) rate x the spacing
    # factor over distinct mention weeks x the per-type pace the person chose —
    # the SAME function `GET /entities/{id}` serves, so the card's pace is the
    # pace charged. Evergreen entities are skipped.
    now = now or datetime.now()
    alpha, floor = decay_policy.spacing_params(settings)
    if tuning is None:
        # G147: the per-type pace the person approved in Settings → Privacy & data. One
        # small file read per cycle; a demo or test settings object without a
        # bank path has none.
        memory_path = getattr(settings, "memory_path", None)
        tuning = decay_tuning.load(memory_path) if memory_path else {}
    # Age counts from when it was said (owner ruling 2026-10-09, amending G170's "an import is not
    # silence"): a page this cycle creates or references keeps its content date (`last_referenced`), and
    # `learned_on` records the day Cicada read it. The gap between the two is silence the conversations
    # themselves prove — the run read everything waiting — so the decay pass charges it in full, once
    # (`decay_policy.silence`); only the time after `learned_on` is ruling 1's capped, live silence.
    # Nothing is charged mid-drain: the batches before the last pass `decay=False`, so the order the
    # conversations are read in, and where the batches break, cannot change what a page ends the drain at.
    learned_on = now.date().isoformat()
    # The pass that charges decay also settles the pages it itself creates or references: they are not in
    # `existing`, so the loop below never sees them. The arithmetic runs in `apply_changes`, on the page
    # as merged, and rides in the commit that writes the page (never the `(decay)` commit, G85).
    # Every create/update carries the pace's inputs (`decay_params`): an old conversation that makes a faded
    # one-off a repeat lifts it to the repeat floor in any batch; only the decay pass's carry `settle`.
    params = {
        "today": learned_on, "alpha": alpha, "floor": floor, "tuning": dict(tuning or {}),
        "archive": float(getattr(settings, "archive_threshold", 0.2)),
        "nudge": float(getattr(settings, "decay_nudge_threshold", 0.4)),
    }
    for change in resolved:
        if change.get("action") not in ("create", "update"):
            continue
        change["learned_on"] = learned_on
        change["decay_params"] = params
        # A memory export entry is no mention (`episode_time`): it settles nothing.
        if decay and not change.get("untimed"):
            change["settle"] = params
    if decay:
        changes.extend(await asyncio.to_thread(_decay_pass, existing, referenced_ids, settings, params, now))
    return changes


def _decay_pass(existing: list[dict], referenced_ids: set[str], settings: Settings, params: dict,
                now: datetime) -> list[dict]:
    """The decay of every page this cycle did not reference, as changes in the pages' order: reads only."""
    changes: list[dict] = []
    alpha, floor, tuning = params["alpha"], params["floor"], params["tuning"]
    # A memory export entry is no week a page came up in (`episode_time`), here as on the card.
    untimed = episode_time.untimed_ids(getattr(settings, "memory_path", None))
    decay_candidates = [e for e in existing if e["id"] not in referenced_ids]
    decay_progress = tqdm(
        total=len(decay_candidates),
        desc="Stage 3: decay",
        unit="ent",
        file=sys.stderr,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}",
        leave=True,
        disable=len(decay_candidates) == 0,
    )
    faded_by_age = 0
    for entity_data in existing:
        entity_id = entity_data["id"]
        if entity_id in referenced_ids:
            continue
        decay_progress.update(1)

        fm = entity_data["frontmatter"]
        status = fm.get("status", "active")
        if status in ("archived", "dropped") and not fm.get(decay_policy.READ_LATE_KEY):
            continue

        clear_late = []
        if fm.get(decay_policy.READ_LATE_KEY):
            placed = _placed_on_time(fm, params, untimed)
            if placed is not None:
                # A conversation read late earlier in this drain, placed on the day it was said; this pass's live
                # silence is in it (at most a week, ruling 1), so nothing more is charged here.
                changes.append({"id": entity_id, "source_episode": "", "trigger": "sleep/decay", **placed})
                continue
            clear_late = [decay_policy.READ_LATE_KEY]   # it lifts nothing: old stays old, decay as usual
            if status in ("archived", "dropped"):
                changes.append({
                    "id": entity_id, "action": "decay", "new_confidence": fm.get("confidence", 0.0),
                    "new_status": status, "source_episode": "", "trigger": "sleep/decay",
                    "decayed_through": _extract_date_string(fm.get("decayed_through")) or now.date().isoformat(),
                    "clear": clear_late,
                })
                continue
        confidence = fm.get("confidence", 0.5)
        effective = decay_policy.effective(fm, alpha=alpha, floor=floor, tuning=tuning, untimed=untimed)
        decay_class, decay_rate = effective.decay_class, effective.rate
        if decay_class is DecayClass.evergreen:
            # An artifact, not a belief: it does not become less true by going
            # unmentioned. No decay math, no decay nudge, never auto-archived.
            continue
        # G85 §2 / Wave-1 1.1: decay is charged exactly once per elapsed interval —
        # from the later of `last_referenced` and the `decayed_through` watermark this
        # pass stamps. Proven silence (last said -> `learned_on`) is charged in full;
        # live silence is capped at MAX_DECAY_DAYS_PER_CYCLE and the watermark advances
        # only by what was charged, so an outage or a paused schedule works off over
        # several cycles instead of one cliff (TODO ruling 1).
        said = _extract_date_string(fm.get("last_referenced"))
        learned = _extract_date_string(fm.get("learned_on"))
        owed = decay_policy.silence(
            said, _extract_date_string(fm.get("decayed_through")), learned, now.date(), MAX_DECAY_DAYS_PER_CYCLE)
        if owed is None:
            # Fallback: single step if we cannot determine last reference
            decay_amount = decay_rate
            decay_today = now.date().isoformat()
        else:
            decay_amount = None
            decay_today = owed.watermark.isoformat()
        if decay_amount is not None:
            new_confidence = max(0.0, confidence - decay_amount)
        else:
            # Proven silence floors just under the question line for a page heard in 2+ conversations
            # (owner 2026-10-09: one-offs archive, repeats fade); live silence carries it on to the archive.
            new_confidence = decay_policy.charge(
                confidence, decay_rate, owed, nudge_threshold=settings.decay_nudge_threshold,
                conversations=decay_policy.conversations(fm.get("source_episodes"), untimed=untimed),
                at_least=fm.get(MENTION_FLOOR_KEY))
        # Faded by its age: heard late, and this pass's proven silence took it below the question line. Marked,
        # it fades and archives quietly from here — a question fires only when live silence carries a page across
        # 0.4 (`decay_policy.asks`), so a page still above the line after its age keeps its question.
        marked = fm.get(decay_policy.FADED_BY_AGE_KEY)
        newly = (not marked and owed is not None and owed.proven_days > 0 and decay_policy.heard_late(said, learned)
                 and new_confidence < settings.decay_nudge_threshold)
        faded = marked or newly
        mark = {decay_policy.FADED_BY_AGE_KEY: decay_today} if newly else {}
        if MENTION_FLOOR_KEY in fm:
            mark["clear"] = [MENTION_FLOOR_KEY]   # the mention's gap is settled: the floor has done its job
        asks = not newly and decay_policy.asks(
            confidence, new_confidence, settings.decay_nudge_threshold, faded_by_age=marked)

        if new_confidence < settings.archive_threshold:
            faded_by_age += 0 if asks or not faded else 1
            changes.append({
                "id": entity_id,
                "action": "archive",
                "new_confidence": new_confidence,
                "new_status": "archived",
                "source_episode": "",
                "trigger": "sleep/decay",
                "decayed_through": decay_today,
                # G118 slice 4: the rule's own why, with its numbers, kept on the page it archives.
                "why": decision_why.archive_rule(last_said=fm.get("last_referenced"), confidence=new_confidence,
                                                 threshold=settings.archive_threshold, at=decay_today),
                **mark,
            })
        elif new_confidence < settings.decay_nudge_threshold:
            faded_by_age += 0 if asks else 1
            changes.append({
                "id": entity_id,
                "action": "decay_nudge" if asks else "decay",
                "new_confidence": new_confidence,
                "new_status": "decaying",
                "source_episode": "",
                "trigger": "sleep/decay",
                "decayed_through": decay_today,
                **mark,
            })
        else:
            changes.append({
                "id": entity_id,
                "action": "decay",
                "new_confidence": new_confidence,
                "new_status": status,
                "source_episode": "",
                "trigger": "sleep/decay",
                "decayed_through": decay_today,
                **({"clear": mark["clear"]} if "clear" in mark else {}),
            })
        if clear_late:
            changes[-1]["clear"] = [*changes[-1].get("clear", []), *clear_late]

    decay_progress.close()
    if faded_by_age:
        logger.info(f"Stage 3: {faded_by_age} page(s) faded by the age of what they came from, below "
                    f"{settings.decay_nudge_threshold} or archived, no question asked")
    return changes


def _light_now(live, job: dict) -> bool:
    """The Writer's light tier would write this page (`writer_tier.Live`): written in its own batch, at the light
    model's price, rather than owed to the person's model."""
    if live is None:
        return False
    try:
        return live.tier_of(job, _change_source_episodes(job["change"]))[0] == writer_tier.LIGHT
    except Exception:  # noqa: BLE001 - a page that cannot be tiered is owed, like any other
        return False


async def _fold_facts(updates: list[dict], existing_by_id: dict[str, dict], judge, settings: Settings,
                      names: "link_names.Names", *, cancel_check=None) -> None:
    """The fact fold's step (`fact_fold`): one ask and one check per page that gains a fact no bullet equals, at most
    ``agent_max_concurrency`` at once, before any page's article or summary call reads its facts. Each page's answer is
    recorded on its change; a page the step did not reach (a cap, a cancel, a failed call) merges as it always has."""
    owner = None
    try:
        from api.services import owner_identity
        owner = owner_identity.owner_name(getattr(settings, "memory_path", None), settings)
    except Exception:  # noqa: BLE001 - a missing owner costs the owner's name in the allowed words, never the step
        owner = None
    # Each new fact is held against every Key Fact its page has: seconds for a page of 12,500 (G238).
    wanted = await asyncio.to_thread(fact_fold.asks, updates, existing_by_id, names=names, owner=owner)
    if not wanted:
        return

    async def run(item):
        return await asyncio.to_thread(fact_fold.decide, item[1], judge)

    concurrency = max(1, int(getattr(settings, "agent_max_concurrency", 1) or 1))
    decided = await _overlap_pages(wanted, run, concurrency=concurrency, cancel_check=cancel_check)
    folded = sum(fact_fold.apply(wanted[i][0], found, getattr(judge, "model", None))
                 for i, found in decided.items())
    logger.info(f"Stage 3: {len(wanted)} page(s) asked which new facts a bullet already says in full, "
                f"{folded} fact(s) folded")


def _edited_page(page: dict) -> bool:
    return _is_human_edited(page.get("frontmatter") or {},
                            entity_body.parse_sections(_strip_claims(page.get("body") or "")))


async def _fold_owed(owed: list[dict], existing_by_id: dict[str, dict], judge, settings: Settings,
                     names: "link_names.Names", finish: "run_finish.Slice", *, cancel_check=None) -> None:
    """The finishing pass's check for repeats (`run_finish`): every fact the run added to a page, held once against all the
    page says, a few at a time (`fact_fold_heal.plan_page`, the shape the judge does best on). The folds ride the page's own
    change to the one writer; a fact whose call failed stays marked for the next run.

    Only while ``finish`` has calls left. A page they run out on keeps the facts not reached yet marked and its text owed,
    and the next slice goes on from there: a page's text is never written before its check is through."""
    from api.services import fact_fold_heal, owner_identity

    try:
        owner = owner_identity.owner_name(getattr(settings, "memory_path", None), settings)
    except Exception:  # noqa: BLE001 - a missing owner costs the owner's name in the allowed words, never the step
        owner = None
    down = {"in_a_row": 0}

    def ask(page_id: str, prompt: str) -> dict:
        if down["in_a_row"] >= 3:   # the engine is gone: the rest stays marked, without a call each to find that out
            raise fact_fold_heal.EngineDown("no answer")
        finish.called(page_id)
        try:
            reply = judge(prompt)
        except Exception:
            down["in_a_row"] += 1
            raise
        down["in_a_row"] = 0
        return reply

    def check(change: dict) -> dict | None:
        page_id = change["id"]
        page = existing_by_id[page_id]
        fm = page.get("frontmatter") or {}
        read = fact_fold_heal.read_page(page_id, fm, page.get("body") or "", max_bullets=sys.maxsize)
        hashes = {b: prose_owed.said_hash(b) for b in read.bullets}
        owed_now, failed = run_finish.repeats(fm), finish.failed.get(page_id, set())
        only = frozenset(b for b, h in hashes.items() if h in owed_now and h not in failed)
        row = None
        if not read.skip and only:   # else edited by a person since, or nothing left of what was added: nothing to check
            try:
                with training_record.about(pages=[page_id]):
                    row = fact_fold_heal.plan_page(
                        read, names, owner, lambda prompt: ask(page_id, prompt), fact_fold_heal.Meter(), only=only, passes=1,
                        fresh=frozenset(b for b, h in hashes.items() if h in run_finish.checked(fm)),
                        may_ask=lambda: finish.hold(page_id, 2), max_calls=2 * len(only) + 2)
            finally:
                finish.let_go(page_id)
        later = {hashes[t] for t in (row or {}).get("unreached") or []}
        missed = {hashes[t] for t in (row or {}).get("unasked") or []} - later
        if missed:
            finish.failed[page_id] = failed = failed | missed   # asked again by the next run, not by this one's next slice
        change["repeats_left"] = [] if read.skip else sorted(later | (failed & set(hashes.values())))
        if later:
            change["repeats_partly"] = True
            change.pop("prose_owed_write", None)
            finish.give_back(page_id)
        elif change.get("prose_owed_write"):
            finish.text_or_later(change)
        return row

    async def run(change: dict):
        if finish.spent:
            change.pop("prose_owed_write", None)
            finish.give_back(change["id"])
            return None
        return await asyncio.to_thread(check, change)

    concurrency = max(1, int(getattr(settings, "agent_max_concurrency", 1) or 1))
    decided = await _overlap_pages(owed, run, concurrency=concurrency, cancel_check=cancel_check)
    folded = 0
    for index, row in decided.items():
        change = owed[index]
        folds = {f["drop"]: f["into"] for f in (row or {}).get("folds") or []}
        # A fact this run added and folded keeps no row of its own, as one folded before it was written never did; an older
        # bullet does (`fact_fold.apply` tells them apart by what is incoming).
        fm = existing_by_id[change["id"]].get("frontmatter")
        hashes = run_finish.repeats(fm) | run_finish.checked(fm)
        change["entity"]["key_facts"] = [t for t in folds if prose_owed.said_hash(t) in hashes]
        folded += fact_fold.apply(change, folds, getattr(judge, "model", None))
        change["entity"]["key_facts"] = []
    logger.info(f"Stage 3: {sum('repeats_left' in c for c in owed)} page(s) checked for facts the run said twice, "
                f"{folded} fact(s) folded")


def _article_context(existing: list[dict], settings: Settings, today: str, memory_path=None) -> dict:
    """What every page's article writer shares, read once per stage: the bank's page names (a ``[[link]]`` must name
    one), each id's display name, and the owner's name (G169) — from ``memory_path`` when the caller names the bank
    (the rebuild script), else the settings' bank (Sleep)."""
    known: set[str] = set()
    names: dict[str, str] = {}
    people: set[str] = set()
    for page in existing:
        fm = page.get("frontmatter") or {}
        names[page["id"]] = str(fm.get("name") or page["id"])
        if fm.get("type") == "person":
            people.add(page["id"])
        known |= {page["id"], names[page["id"]], *(str(a) for a in fm.get("aliases") or [] if a)}
    owner = None
    try:
        from api.services import owner_identity
        owner = owner_identity.owner_name(memory_path or getattr(settings, "memory_path", None), settings)
    except Exception:  # noqa: BLE001 - a missing owner costs the name, never the article
        owner = None
    return {"known": known, "names": names, "people": people, "owner": owner, "today": today,
            "spellings": link_names.Names(existing),
            "max_chars": int(getattr(settings, "page_article_max_input_chars", 60000) or 60000),
            "min_material": int(getattr(settings, "page_article_min_material", entity_article.MIN_MATERIAL)
                                or entity_article.MIN_MATERIAL)}


_LINK = __import__("re").compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")


def _linkable(original_body: str, record: dict, names: dict[str, str], known: set[str],
              spellings: "link_names.Names | None" = None) -> list[str]:
    """The pages this one already links to — in its prose, its Related block, its claims — by display name: one name
    a page, whichever spelling a link used (``spellings``), so the writer is never offered a page's alias beside its
    name as if they were two pages."""
    from api.services.claims import parse_claims

    found = set(_LINK.findall(original_body or ""))
    found |= set(_LINK.findall("\n".join(str(v) for v in record.values())))
    try:
        found |= {names.get(c.object, "") for c in parse_claims(original_body or "") if c.object_kind == "node"}
    except Exception:  # noqa: BLE001
        pass
    if spellings is not None:
        found = {spellings.canonical(n) or n for n in found if n}
    lowered = {k.lower() for k in known}
    return sorted(n for n in found if n and n.strip().lower() in lowered)


def _article_job(change: dict, existing_entity: dict, new_entity: dict, context: dict) -> dict | None:
    """The article writer's inputs for one page, or ``None`` (over budget: the page keeps the deterministic merge)."""
    fm = existing_entity.get("frontmatter", {}) or {}
    from api.services.claims import strip_claims_block

    original = existing_entity.get("body", "")
    entity_type = new_entity.get("type") or fm.get("type", "concept")
    name = str(fm.get("name") or new_entity.get("name") or change["id"])
    fields = {k: new_entity.get(k) or [] for k in ("key_facts", "history_entries", "links", "open_questions")}
    fields[fact_policy.FOLDS_KEY] = new_entity.get(fact_policy.FOLDS_KEY) or {}
    record = entity_article.record_sections(strip_claims_block(original), str(entity_type), fields)
    spellings = context.get("spellings")
    scope = spellings.scope(str(change.get("id") or "") or None) if spellings is not None else None
    inputs = entity_article.build(
        name=name, entity_type=str(entity_type), frontmatter=fm, original_body=original, record=record,
        incoming=new_entity, today=context["today"],
        update_days=sorted({*prose_owed.days(fm), *_change_dates(change)}), owner=context["owner"],
        linkable=_linkable(original, record, context["names"], context["known"], scope),
        same_page=scope, owed_said=prose_owed.said_hashes(fm))
    # A hub page's record (the owner's: thousands of activity claims) is more than one prompt holds: the writer gets
    # its strongest inputs (`entity_article.fit`); the record below the article keeps every one.
    inputs = entity_article.fit(inputs, max_chars=context["max_chars"], people=context.get("people") or ())
    prompt = entity_article.prompt(inputs, max_chars=context["max_chars"])
    if prompt is None:
        return None
    return {"inputs": inputs, "prompt": prompt, "name": name,
            "aliases": [str(a) for a in fm.get("aliases") or [] if a], "known": context["known"]}


def _page_job(change: dict, existing_by_id: dict[str, dict], settings: Settings,
              article_context: dict | None = None) -> dict | str | None:
    """What Stage 3 asks the engine about one update, decided without a call: ``None`` when the page gets no call,
    ``"reread"`` for a re-read that says nothing new, else the call's inputs. A function of the change and the
    pages as they were read before the stage — never of another page's answer — which is what lets the calls
    overlap (`_overlap_pages`).

    ``article_context`` (``page_articles_enabled``): a machine page resting on 2+ conversations, or on one whose
    record gives the writer enough to connect (`entity_article.worth_writing`), gets the article writer's one call in
    place of the synthesis call (`entity_article`); a stub (one conversation, less material) gets no write call (the
    deterministic merge), nor does a one-conversation page over the budget. A page that already has its stamped
    Article is never handed to the summary or legacy rewrite, setting on or off: those replace the lead the writer
    owns."""
    entity_id = change["id"]
    existing_entity = existing_by_id.get(entity_id)
    if not existing_entity:
        return None
    new_entity = change.get("entity", {}) or {}
    new_desc = (new_entity.get("description") or "").strip()
    new_history = new_entity.get("history_entries", []) or []
    fm0 = existing_entity.get("frontmatter", {}) or {}
    page_sections = entity_body.parse_sections(_strip_claims(existing_entity.get("body", "")))
    has_article = entity_article.stamped(fm0, page_sections)
    if article_context is not None or has_article:
        # What the update says about the thing: Stage 1 fills `summary` (an older payload, `description`).
        new_desc = _entity_summary(new_entity)
    owed_write = bool(change.get("prose_owed_write"))
    if owed_write and article_context is None and run_finish.on(settings) and not has_article \
            and str(fm0.get("status") or "active") != "dropped":
        return _owed_job(change, existing_entity, page_sections)
    if owed_write and (article_context is None or str(fm0.get("status") or "active") == "dropped"):
        return None   # articles switched off since, or the person dropped the page: it keeps its merge
    if article_context is not None:
        if _is_human_edited(fm0, page_sections):
            return None
        if not owed_write and not (_entity_summary(new_entity) or new_history or any(
                new_entity.get(k) for k in ("key_facts", "links", "open_questions"))):
            return None
        sources = set(_change_source_episodes(change))
        if (not owed_write and sources and not sources - set(fm0.get("source_episodes") or [])
                and not entity_body.adds_anything(existing_entity.get("body", ""), _entity_summary(new_entity),
                                                  new_entity.get("key_facts") or [])):
            return "reread"
        writer = _article_job(change, existing_entity, new_entity, article_context)
        over_budget = writer is None
        if owed_write and writer is None:
            if run_finish.on(settings) and not has_article:
                return _owed_job(change, existing_entity, page_sections)
            return None   # over the writer's budget now: the page keeps its merge
        if writer is not None and not owed_write and not entity_article.worth_writing(
                fm0, sources, writer["inputs"], min_material=article_context.get("min_material")):
            writer = None
        if writer is None and not has_article and not (over_budget and entity_article.eligible(fm0, sources)):
            has_article = True   # a stub: the deterministic merge, no write call
        if writer is None and not has_article:
            article_context = None   # over budget, never written: today's path below
        else:
            if writer is None:
                return None   # an article page or a stub: the deterministic merge, no call (G98: no contradiction call)
            change_days = _change_dates(change)
            return {
                "change": change, "new_entity": new_entity, "new_desc": new_desc, "new_history": new_history,
                "section_aware": False, "existing_body": existing_entity.get("body", ""),
                "entity_type": new_entity.get("type") or fm0.get("type", "concept"),
                "entity_name": new_entity.get("name") or fm0.get("name", entity_id),
                "page_said": _extract_date_string(fm0.get("last_referenced")), "change_days": change_days,
                "source_reference_date": _latest_change_date(change) or (change_days[-1] if change_days else None),
                "article": writer, "no_rewrite": False,
            }
    section_aware = getattr(settings, 'summary_synthesis_enabled', False)
    if section_aware:
        new_desc = _entity_summary(new_entity)
        if _is_human_edited(existing_entity.get('frontmatter', {}),
                            entity_body.parse_sections(existing_entity.get('body', ''))):
            return None
    if not new_desc and not new_history and not (section_aware and any(
            new_entity.get(k) for k in ('key_facts', 'links', 'open_questions'))):
        return None

    existing_body = existing_entity.get("body", "")
    fm = existing_entity.get("frontmatter", {}) or {}
    sources = set(_change_source_episodes(change))
    if (sources and not sources - set(fm.get("source_episodes") or [])
            and not entity_body.adds_anything(existing_body, _entity_summary(new_entity),
                                              new_entity.get("key_facts") or [])):
        # A re-read of conversations the page already credits (a resumed conversation, G104) in which
        # every summary sentence and fact is one the page already holds: nothing to rewrite or re-check.
        # A re-read that brings anything else still gets both calls.
        return "reread"
    if has_article:
        return None   # a stamped Article outside the writer: the deterministic merge, no call (G98)
    change_days = _change_dates(change)
    return {
        "change": change,
        "new_entity": new_entity,
        "new_desc": new_desc,
        "new_history": new_history,
        "section_aware": section_aware,
        "existing_body": existing_body,
        "entity_type": new_entity.get("type") or fm.get("type", "concept"),
        "entity_name": new_entity.get("name") or fm.get("name", entity_id),
        "page_said": _extract_date_string(fm.get("last_referenced")),
        "change_days": change_days,
        # The prompt's fallback line may use a day recovered from an id; the stored fields never do.
        "source_reference_date": _latest_change_date(change) or (change_days[-1] if change_days else None),
        "no_rewrite": False,
    }


#: What the run said about one page, as its text is written from it: the newest lines that fit, most pages all of them.
OWED_INFO_CHARS = 24000


def _owed_job(change: dict, page: dict, sections: dict[str, str]) -> dict | None:
    """The one text call of a page whose text waited for the run to finish (`run_finish`), written the older way (a Summary,
    no article): the page as it stood before the run, and beside it EVERY line the run added, each with the day it was said,
    oldest first. ``None`` when nothing the run added is left on it, or a person edited the page since."""
    fm = page.get("frontmatter") or {}
    if _is_human_edited(fm, sections):
        return None
    said_on = prose_owed.said_on(fm)
    folded = {fact_policy.normalized(t) for t in (change.get("entity") or {}).get(fact_policy.FOLDS_KEY) or {}}
    before = dict(sections)
    new: dict[str, list[tuple[str, str]]] = {}
    for title in ("Key Facts", "History"):
        kept = []
        for line in entity_body._bullet_lines(sections.get(title, "")):
            if title == "Key Facts" and fact_policy.normalized(line) in folded:
                continue
            day = said_on.get(prose_owed.said_hash(line))
            if day is None:
                kept.append(line)
            else:
                new.setdefault(title, []).append((day, line))
        before[title] = entity_body._bullets_block(kept)
    if not new:
        return None
    facts, room, lines = sorted(new.get("Key Facts", []), key=lambda t: t[0]), OWED_INFO_CHARS, []
    for day, text in reversed(facts):   # past the room the oldest go unsaid here: they stay on the page either way
        line = f"- {f'({day}) ' if day else ''}{text}"
        room -= len(line)
        if room < 0:
            logger.info(f"Stage 3: {len(facts) - len(lines)} older line(s) of {change['id']} left out of its text's input")
            break
        lines.append(line)
    history = []
    for _day, text in new.get("History", []):
        dated = _HISTORY_LINE.match(text)
        history.append({"date": dated.group(1), "event": dated.group(2)} if dated else {"event": text})
    days = prose_owed.days(fm)
    desc = ("Each line with the day it was said, oldest first. The page keeps these lines and the dated entries below "
            "word for word: never repeat one as a history entry.\n" + "\n".join(reversed(lines)))
    return {
        "change": change, "new_entity": change.get("entity") or {}, "new_desc": desc,
        "new_history": history[-OWED_HISTORY:], "section_aware": False, "owed_text": True,
        "existing_body": entity_body.render_sections({k: v for k, v in before.items() if (v or "").strip()}),
        "entity_type": str(fm.get("type") or "concept"), "entity_name": str(fm.get("name") or change["id"]),
        "page_said": (prose_owed.stamp_of(fm) or {}).get("before"), "change_days": days,
        "source_reference_date": days[-1] if days else None, "no_rewrite": False,
    }


def _without_said_in_summary(sections: dict[str, str], frontmatter: dict) -> dict[str, str]:
    """A sentence a batch kept in Key Facts until the page's text was written leaves it when the new Summary says it."""
    held = prose_owed.said_hashes(frontmatter)
    said = entity_body._summary_sentences(sections.get("Summary", ""))
    lines = entity_body._bullet_lines(sections.get("Key Facts", ""))
    kept = [line for line in lines if prose_owed.said_hash(line) not in held or not fact_policy.covered(line, said)]
    return sections if len(kept) == len(lines) else {**sections, "Key Facts": entity_body._bullets_block(kept)}


OWED_HISTORY = 100
_HISTORY_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}): (.+)$", re.DOTALL)


def _create_job(change: dict, context: dict) -> dict | None:
    """A new page's article (owner 2026-10-17, "uncap what the agents can write to"): the writer's one call when the
    page's first record — what its conversations said, its facts, dated lines and questions — is enough to connect
    (`entity_article.worth_writing`), else ``None`` (the page is created as today, no call). A create has nothing to
    contradict, so no contradiction call."""
    entity = change.get("entity") or {}
    if str(entity.get("type") or "") == "media":   # a saved item has its own card, as in the rebuild
        return None
    if not (_entity_summary(entity) or any(entity.get(k) for k in ("key_facts", "history_entries", "open_questions"))):
        return None
    sources = _change_source_episodes(change)
    fm = {"name": entity.get("name") or change["id"], "type": entity.get("type") or "concept",
          "created": _earliest_change_date(change) or context["today"], "source_episodes": [],
          "aliases": alias_policy.keep(entity.get("aliases") or [])}
    writer = _article_job(change, {"frontmatter": fm, "body": ""}, entity, context)
    if writer is None or not entity_article.worth_writing({}, sources, writer["inputs"],
                                                          min_material=context.get("min_material")):
        return None
    return {"change": change, "new_entity": entity, "new_desc": "", "new_history": [], "section_aware": False,
            "existing_body": "", "entity_type": fm["type"], "entity_name": fm["name"], "page_said": None,
            "change_days": _change_dates(change), "source_reference_date": None, "article": writer,
            "no_rewrite": False}


def _strip_claims(body: str) -> str:
    from api.services.claims import strip_claims_block

    return strip_claims_block(body or "")


def _new_fields(frontmatter: dict, entity_id: str, new_entity: dict) -> dict:
    """What an update brings, as Stage 5 hands it to the page's composers."""
    return {
        'name': frontmatter.get('name', entity_id),
        'type': frontmatter.get('type', 'concept'),
        "summary": _entity_summary(new_entity),
        "key_facts": new_entity.get("key_facts", []) or [],
        "history_entries": new_entity.get("history_entries", []) or [],
        "links": new_entity.get("links", []) or [],
        "open_questions": new_entity.get("open_questions", []) or [],
        fact_policy.FOLDS_KEY: new_entity.get(fact_policy.FOLDS_KEY) or {},
    }


def _composed(job: dict, result, existing_by_id: dict) -> str | None:
    """The page prose Stage 5 would write from one write's ``result`` (an article payload or a synthesized body), by
    the same composers and with no write: what `writer_tier.check` compares against the page as it stands. A new
    page's article is composed from an empty page, as its create branch does."""
    if not result:
        return None
    change, new_entity = job["change"], job["new_entity"]
    page = existing_by_id.get(change["id"]) or {}
    fm = page.get("frontmatter") or {}
    prose_body = _strip_claims(page.get("body") or "")
    if isinstance(result, dict):
        if change.get("action") == "create":
            fields = {k: new_entity.get(k, []) or [] for k in ("key_facts", "history_entries", "links", "open_questions")}
            sections = entity_article.compose("", str(job["entity_type"]), fields, result)
        else:
            sections = entity_article.compose(prose_body, str(fm.get("type", "concept")),
                                              _new_fields(fm, change["id"], new_entity),
                                              page_edits.correct_article(fm, result))
        return entity_body.render_sections(sections)
    if job.get("section_aware"):
        return _strip_claims(str(result))
    sections = entity_body.adopt_rewrite(
        entity_body.upgrade_legacy_to_v2(prose_body, str(fm.get("type", "concept"))),
        entity_body.parse_sections(_strip_claims(str(result))))
    return entity_body.render_sections(
        entity_body.merge_sections_fallback(sections, {**_new_fields(fm, change["id"], new_entity), 'summary': ''}))


async def _write_article(job: dict, settings: Settings, *, stage: str = "merge") -> dict | None:
    """The article writer's one call (`entity_article`): ``entity_article.payload`` for Stage 5, or ``None`` when
    the answer is not a valid article (the page keeps the deterministic merge, no retry)."""
    writer = job["article"]
    completion = _litellm().acompletion
    llm_fn = resolve_llm_fn(settings, model=settings.effective_consolidation_model, completion=completion,
                            stage=stage)
    response = await llm_fn(messages=entity_article.messages(writer["prompt"]),
                            response_format={"type": "json_object"}, extra_body=MERGE_EXTRA_BODY)
    raw = json_parse.parse_json_object(response.choices[0].message.content)
    written = entity_article.parse(raw, writer["inputs"], name=writer["name"], aliases=writer["aliases"],
                                   known=writer["known"])
    if written is None:
        logger.debug(f"Article for {job['change']['id']}: not a valid article; the page keeps the merge")
        return None
    from api.services import engine_identity

    plan_ids = await engine_identity.aidentities(settings)
    if plan_ids and engine_identity.leaks(raw, writer["prompt"], plan_ids):
        # Perf report 2026-10-24, item 1: the article carries the plan account's identity, which the record never
        # gave it. The page keeps the deterministic merge.
        logger.info(f"Article for {job['change']['id']}: carried the engine's own account; the page keeps the merge")
        return None
    if written.dropped:
        logger.debug(f"Article for {job['change']['id']}: left out {written.dropped}")
    return entity_article.payload(writer["inputs"], written, name=writer["name"], aliases=writer["aliases"])


async def _decide_page(job: dict, settings: Settings, cycle_day: str, *, stage: str = "merge") -> str | dict | None:
    """One page's write call — the article, the synthesis, or none (a stub): the synthesized body or article, or
    ``None``. Writes nothing and touches no other page. ``stage`` labels
    the call (``writer_tier.STAGE`` for the light tier's shadow write)."""
    entity_id = job["change"]["id"]
    synthesized = None
    try:
        with training_record.about(pages=[entity_id], episodes=_change_source_episodes(job["change"])):
            if job.get("article"):
                synthesized = await _write_article(job, settings, stage=stage)
            elif job.get("no_rewrite"):
                synthesized = None   # an article page or a stub: the deterministic merge
            else:
                synthesized = await _synthesize_entity_update(
                    entity_name=job["entity_name"],
                    entity_type=job["entity_type"],
                    existing_body=job["existing_body"],
                    new_description=job["new_desc"],
                    new_history_entries=job["new_history"],
                    source_reference_date=job["source_reference_date"],
                    settings=settings,
                    page_last_referenced=job["page_said"],
                    source_dates_seen=job["change_days"],
                    today=cycle_day,
                    new_fields=job["new_entity"] if job["section_aware"] else None,
                    **({"summary_only": True} if job.get("owed_text") else {}),
                    stage=stage,
                )
    except engine_errors.EngineError:
        # G74(a), M2: an ENGINE failure is not "nothing to synthesize" —
        # flattening it here let a partial throttle silently skip
        # synthesis for every entity while the cycle still committed and
        # reported "Completed". Propagate so the cycle stops with the
        # episode queue intact, same contract as the resolver's judge.
        raise
    except Exception as e:
        logger.debug(f"Synthesis failed for {entity_id}: {e}")
    return synthesized


async def _overlap_pages(jobs: list, run, *, concurrency: int, cancel_check=None, on_done=None) -> dict[int, object]:
    """Run ``run(job)`` for each job with at most ``concurrency`` in flight; ``{index: result}`` for each finished.

    Jobs start in list order — ``concurrency`` workers take the next one — so 1 is the serial loop. Before each
    start ``cancel_check`` is polled; once it says stop, or any job raises, nothing new starts and the jobs in
    flight are waited out (a plan call runs in a worker thread and is never interrupted; none outlives the stage).
    Then the error of the EARLIEST job that raised is re-raised, the same object: every job before it started and
    finished, so it is the error the serial loop would have met first (a plan limit is still the drain's pause)."""
    results: dict[int, object] = {}
    errors: dict[int, BaseException] = {}
    state = {"next": 0, "stopped": False}

    async def worker() -> None:
        while not state["stopped"] and state["next"] < len(jobs):
            if cancel_check is not None and cancel_check():
                state["stopped"] = True
                return
            index = state["next"]
            state["next"] += 1
            try:
                results[index] = await run(jobs[index])
            except Exception as exc:  # noqa: BLE001 - re-raised below, after the jobs in flight finish
                errors[index] = exc
                state["stopped"] = True
                return
            if on_done is not None:
                on_done()

    workers = [asyncio.create_task(worker()) for _ in range(min(max(1, concurrency), len(jobs)))]
    try:
        await asyncio.gather(*workers)
    finally:
        state["stopped"] = True
        for task in workers:
            if not task.done():
                task.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)
    if errors:
        raise errors[min(errors)]
    return results


def _new_aliases(memory_path, page_id: str, aliases, own_type: str = "") -> list[str]:
    """Sleep's NEW aliases for a page: no reference (`alias_policy`), never the name of another page the record
    already holds as a different or related thing (`wrong_aliases.names_other_thing`, 2026-10-29) — that name is
    the other thing's, and an alias of it would raise "same as?" between the two on every batch — and never the title
    of another live page of a thing that is not a person (`wrong_aliases.title_of_other_page`: a title outranks an
    alias, the birth half of G21's alias collisions). Both halves apply to a page being born as to one updated."""
    return [a for a in alias_policy.keep(aliases)
            if not wrong_aliases.names_other_thing(memory_path, page_id, a)
            and not wrong_aliases.title_of_other_page(memory_path, page_id, a, own_type)]


def apply_changes(changes: list[dict], memory_path) -> None:
    """Write entity changes to disk."""
    with section_provenance.shared_scans() as scans:   # one page's text is cut into items once, not at every step
        _apply_changes(changes, memory_path, scans)


def _apply_changes(changes: list[dict], memory_path, scans: dict) -> None:
    entities_dir = memory_path / "entities"

    write_progress = tqdm(
        total=len(changes),
        desc="Stage 5: write",
        unit="ent",
        file=sys.stderr,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}",
        leave=True,
        disable=len(changes) == 0,
    )
    # `graph_edges.yaml`, read once on the first update that needs it: nothing in this loop writes it
    # (`inbox_generator.generate` merges new edges after), and it grows with the bank — one read per merged entity
    # was most of a Sleep batch on a 2,000-page bank.
    edges_by_entity: dict[str, list[dict]] | None = None
    untimed_ids: frozenset[str] | None = None   # the bank's memory-export ids, read on the first settle
    linkedin = None   # the kept LinkedIn connections, read on the first person born (`linkedin_people.Attacher`)
    follows = None    # the kept followed accounts, read on the first page of a type they attach to (`follows_people.Attacher`)
    decay_hold = None  # the decay state held off pages left unwritten (`decay_held`), on the first decay change
    for change in changes:
        write_progress.update(1)
        scans.clear()
        entity_id = change["id"]
        action = change["action"]
        filepath = entities_dir / f"{entity_id}.md"

        learned = change.get("learned_on") or str(date.today())
        if action == "create":
            entity = change.get("entity", {})
            created_date = _earliest_change_date(change) or str(date.today())
            last_referenced = _latest_change_date(change) or created_date
            # The closed type set, held again where the page is born (`entity_types`): a pending line or a payload
            # read before the extraction rail existed may still carry `organization`.
            entity_type = declared_type = entity_types.in_set(entity.get("type"))
            if entity_type == "project":
                # Ruling 56: Sleep never makes a project, whatever a merged payload ended up saying.
                entity_type = project_birth.FALLBACK_TYPE
                change[project_birth.PROPOSED_KEY] = "project"
            # Stage-1 may PROPOSE a class; `agent_class` re-applies the rail here
            # so an `evergreen` that slipped past extraction can never be written, nor a `volatile` person or company.
            decay_class = (
                decay_policy.agent_class(entity.get("decay_class"), declared_type)
                or decay_policy.default_class_for(entity_type)
            )
            frontmatter = {
                "name": entity.get("name", entity_id.replace("-", " ").title()),
                "type": entity_type,
                "status": "active",
                "confidence": entity.get("confidence", 0.5),
                "created": created_date,
                # Heard only in a memory export entry: never mentioned in a conversation, so no last mention,
                # and its silence clock starts the day Cicada learned it.
                **({"decayed_through": learned} if change.get("untimed") else {
                    "last_referenced": last_referenced,
                    # Age counts from when it was said: nothing is charged before the mention, and the decay
                    # pass of the run that read it charges the silence since (`decay_policy.silence`).
                    "decayed_through": last_referenced,
                    "learned_on": learned,
                }),
                **decay_policy.frontmatter_fields(decay_class),
                "source_episodes": _change_source_episodes(change),
                "tags": entity.get("tags", []) or [],
                # A reference ("the lock", "my app") is not a name: kept, it would draw this page to every judge
                # call those common words recur in (`alias_policy`).
                "aliases": _new_aliases(memory_path, entity_id, entity.get("aliases", []) or [], entity_type),
                "related": [],
                "version": 1,
                "layout_version": 2,
                # A person known only by their relation to the owner: the relation, and no name yet (`role_people`).
                **role_people.create_fields(entity),
            }
            # G61 S3-b: Stage 1's optional official site is stored UNVERIFIED (`fact_sources.propose_site`: pure, no
            # network, never over a tombstone or an existing `website`); Cicada's own read confirms it later and only
            # a trusted site ever draws a picture. `added_by: agent` — this seam is not handed the engine's model id
            # (the commit's `Cicada-Author` still names it).
            if entity.get("website") and str(entity_type).lower() in ("company", "tool", "project"):
                fact_sources.propose_site(frontmatter, str(entity["website"]), added_by="agent")
            if change.get(project_birth.PROPOSED_KEY) == "project" and entity_type == project_birth.FALLBACK_TYPE:
                # A thing Stage 1 called a project, over the promotion bar: a concept page that the person or an agent
                # on their ask may later start (`project_birth.start_page`), with what Sleep read about it.
                frontmatter[project_birth.PROPOSED_KEY] = "project"
                if isinstance(change.get("project_birth"), dict):
                    frontmatter["born"] = change["project_birth"]
            if change.get("contacts_card") and entity_type == "person":
                # Owner ruling 2026-10-20: a page promoted on a waiting card's first mention is born with the card's
                # sources and photo — what a Contacts sync writes on a matched page (`contacts_local.seed_page`).
                from api.services import contacts_local

                try:
                    contacts_local.seed_page(memory_path, frontmatter, entity_id, change["contacts_card"])
                except Exception as exc:  # noqa: BLE001 — the page is still born; the tail's rematch retries
                    logger.warning(f"Stage 5: a card's sources were not seeded ({type(exc).__name__})")
            article = change.get("article")
            if article:
                # A new page with enough to say is written as an article from the start (`_create_job`): the record
                # as the extraction gave it, the lead and Article above it, the summary sentences it does not carry
                # as Key Facts — the same compose an update uses, from an empty page.
                sections = entity_article.compose("", str(entity_type), {
                    "key_facts": entity.get("key_facts", []) or [],
                    "history_entries": entity.get("history_entries", []) or [],
                    "links": entity.get("links", []) or [],
                    "open_questions": entity.get("open_questions", []) or []}, article)
                body = entity_body.render_sections(sections)
                selected = _selected_page_inputs(entity, entity_body.parse_sections(body))
                selected[section_provenance.INPUTS] = list(selected.get(section_provenance.INPUTS) or []) + list(
                    article.get("records") or [])
                entity_article.stamp(frontmatter, entity_body.parse_sections(body), written=learned)
                section_provenance.refresh(frontmatter, "", body, selected)
            else:
                body = entity_body.compose_body_v2(
                    summary=_entity_summary(entity),
                    key_facts=entity.get("key_facts", []) or [],
                    history_entries=entity.get("history_entries", []) or [],
                    related=[],
                    links=entity.get("links", []) or [],
                    open_questions=entity.get("open_questions", []) or [],
                    name=frontmatter['name'], entity_type=entity_type,
                )
                section_provenance.refresh(frontmatter, "", body,
                    _selected_page_inputs(entity, entity_body.parse_sections(body)))
                if change.get(prose_owed.KEY):
                    # Its article is written once, when the run finishes (`prose_owed`).
                    held = prose_owed.held_sentences(
                        _entity_summary(entity), entity_body.parse_sections(body).get("Key Facts", ""),
                        [frontmatter["name"]], before=entity_body._bullets_block(list(entity.get("key_facts") or [])))
                    prose_owed.mark(frontmatter, since=learned, update_days=change[prose_owed.KEY].get("days"),
                                    said_texts=held)
            if change.get("settle"):
                untimed_ids = _untimed_once(untimed_ids, memory_path)
                _settle(frontmatter, change["settle"], untimed_ids)
            if entity_type == "person":
                # G245 (ruling 78, owner 2026-11-24): the person gets the page, never the connection — the kept LinkedIn
                # connection that matches the person being born attaches in this same write, not at the night's tail.
                # Refusals (a same-name doubt, two connections or two pages of one name) write nothing.
                from api.services import linkedin_people

                try:
                    linkedin = linkedin or linkedin_people.Attacher(memory_path)
                    # A page one full-name mention of a connection made takes the link only as a proposal (`entity_resolver`'s
                    # `LINKEDIN_MENTION_KEY`); every other birth records the match as it is.
                    frontmatter, body = linkedin.attach(
                        frontmatter, body, entity_id,
                        how=linkedin_people.MATCH_ALIAS if change.get("linkedin_mention") else None)
                except Exception as exc:  # noqa: BLE001 — the page is still born; the tail's rematch retries
                    logger.warning(f"Stage 5: a LinkedIn connection was not attached ({type(exc).__name__})")
            from api.services import follows_people

            if entity_type in follows_people.ATTACH_TYPES:
                # Ruling 79 (b): a followed account attaches to a page being born (a person, organisation or tool), never
                # the reason one is made; a name alone is only a proposed link. The tail's rematch retries.
                try:
                    follows = follows or follows_people.Attacher(memory_path)
                    frontmatter, body = follows.attach(frontmatter, body, entity_id)
                except Exception as exc:  # noqa: BLE001 — the page is still born
                    logger.warning(f"Stage 5: a followed account was not attached ({type(exc).__name__})")
            # G118: a name Stage 2's judge joined onto this new page keeps the judge's own why, and its model.
            for row in decision_why.join_rows(change, learned):
                decision_why.add_to_page(frontmatter, row)
            markdown_parser.write(filepath, frontmatter, body)

        elif action == "update" and filepath.exists():
            parsed = markdown_parser.parse(filepath)
            # Ruling 56: a fallback page records what Sleep read about its thing, once, and stays what it is.
            project_birth.note_signal(parsed.frontmatter, change.get("project_birth"))
            # A memory export entry alone is no re-mention ("facts yes, activity no", `episode_time`): its facts
            # and source land below, but the last mention, the silence clock and the status stay.
            mentioned = not change.get("untimed")
            last_said = _extract_date_string(parsed.frontmatter.get("last_referenced"))
            lift = False
            if mentioned:
                fm = parsed.frontmatter
                known = {str(ep) for ep in decay_policy._as_list(fm.get("source_episodes"))}
                said_before = _extract_date_string(fm.get("last_referenced"))
                charged = _extract_date_string(fm.get("decayed_through"))
                heard = _latest_change_date(change) or str(date.today())
                said = _max_date(said_before, heard)
                fm["last_referenced"] = said
                if decay_policy.owed(said_before, charged, _extract_date_string(fm.get("learned_on"))):
                    # Not yet settled (read earlier in this run, or in one that stopped): age counts from the
                    # latest mention, and the decay pass that settles it charges from there.
                    if said_before is None or said > said_before:
                        fm["learned_on"] = _max_date(_extract_date_string(fm.get("learned_on")), learned)
                elif charged is None or heard >= charged:
                    # A settled page mentioned in a conversation no charge has covered yet: the counter-signal
                    # to decay. Recovery (G66 §1.6) — `dropped` is deliberately excluded: the person dismissed
                    # that entity and it is never resurfaced. Its clock restarts when it was said; the gap until
                    # Cicada read it is proven silence, charged once by the pass that settles it — never below
                    # where the page stood before the mention (`MENTION_FLOOR_KEY`). The revival is
                    # `max(current, 0.6)` whatever the status (read on time, owner 2026-10-16): a mention read late
                    # lifts an active page as far, so when a conversation is read never changes where a page ends.
                    evergreen = decay_policy.resolve(fm)[0] is DecayClass.evergreen
                    if not evergreen:
                        fm.setdefault(MENTION_FLOOR_KEY, float(fm.get("confidence", 0.0) or 0.0))
                    status = str(fm.get("status", "active"))
                    if status in ("decaying", "archived"):
                        fm["status"] = "active"
                        _clear_correction_archive(fm)   # a real mention reopens a page a correction archived
                    # An evergreen page never decays, so an active one stays where it is; a decaying or archived
                    # one (hand-archived, or settled before it became evergreen) is revived as before (G66 §1.6).
                    if status in ("decaying", "archived") or (status == "active" and not evergreen):
                        fm["confidence"] = max(float(fm.get("confidence", 0.0) or 0.0), RECOVERY_CONFIDENCE)
                    fm.pop(decay_policy.FADED_BY_AGE_KEY, None)   # back in the person's words: asked like any page
                    fm["decayed_through"] = _max_date(charged, heard)
                    fm["learned_on"] = learned
                else:
                    # A conversation from before the watermark, read late (a newly connected source's history, an
                    # export imported later): it counts as if Cicada had read it the day it was said (owner
                    # 2026-10-16) — revived that day and charged the silence since, never lower than the page
                    # stands. Placed by the decay pass (`_revive_on_time`, from `READ_LATE_KEY`), so nothing is
                    # charged mid-drain; the clock and `learned_on` stay, the watermark already covers the days
                    # since. If it makes a one-off faded by its age a repeat, the repeat floor applies below too.
                    untimed_ids = _untimed_once(untimed_ids, memory_path)
                    late = _new_mention_day(change, known, untimed_ids)
                    if late and decay_policy.resolve(fm)[0] is not DecayClass.evergreen \
                            and str(fm.get("status", "active")) in _STATUS_RANK:
                        fm[decay_policy.READ_LATE_KEY] = _max_date(
                            _extract_date_string(fm.get(decay_policy.READ_LATE_KEY)), late)
                    lift = bool(fm.get(decay_policy.FADED_BY_AGE_KEY))
            parsed.frontmatter["version"] = parsed.frontmatter.get("version", 1) + 1

            episodes = parsed.frontmatter.get("source_episodes", [])
            for source_ep in _change_source_episodes(change):
                if source_ep and source_ep not in episodes:
                    episodes.append(source_ep)
            parsed.frontmatter["source_episodes"] = episodes

            # Merge new tags
            new_entity = change.get("entity", {})
            new_tags = new_entity.get("tags", []) or []
            if new_tags:
                existing_tags = set(parsed.frontmatter.get("tags", []) or [])
                parsed.frontmatter["tags"] = sorted(existing_tags | set(new_tags))

            # Merge new aliases
            # Only Sleep's NEW aliases are filtered: what the page already lists (a hand-added one too) stays.
            new_aliases = _new_aliases(memory_path, entity_id, new_entity.get("aliases", []) or [],
                                       str(parsed.frontmatter.get("type") or ""))
            # 2026-10-29: never another live page's own name (a crossed alias; `alias_policy.names_another_page`).
            new_aliases = [a for a in new_aliases if not alias_policy.names_another_page(a, entity_id, entities_dir)]
            # G198: an alias an edit removed stays removed (`aliases_removed`, like `sources_removed`).
            new_aliases = page_edits.keep_aliases(parsed.frontmatter, new_aliases)
            if new_aliases or parsed.frontmatter.get("aliases"):
                existing_aliases = parsed.frontmatter.get("aliases", []) or []
                merged_aliases = list(existing_aliases)
                seen = {a.lower() for a in merged_aliases}
                for alias in new_aliases:
                    if alias and alias.lower() not in seen:
                        merged_aliases.append(alias)
                        seen.add(alias.lower())
                parsed.frontmatter["aliases"] = merged_aliases

            # M5e rule 3c (§8): on a HUMAN-EDITED page the agent may never
            # regenerate-away human prose. Detect human-editedness from the RAW
            # body (the lossy v2 lift folds non-canonical hand-added headings
            # into Key Facts, so the detector + preservation must run BEFORE the
            # lift). A page is human-edited if frontmatter says so, or the raw
            # body carries a non-canonical H2 the agent pipeline never emits.
            from api.services.claims import preserve_claims_blocks, strip_claims_block

            original_body = parsed.body
            prose_body = strip_claims_block(original_body)
            raw_sections = entity_body.parse_sections(prose_body)
            human_edited = _is_human_edited(parsed.frontmatter, raw_sections)

            synthesized_body = change.get("synthesized_body")
            new_fields = _new_fields(parsed.frontmatter, entity_id, new_entity)
            # G198: the writer's article with the page's pinned corrections in, records and all.
            article = page_edits.correct_article(parsed.frontmatter, change.get("article"))
            if article and not human_edited:
                # The article writer (`entity_article`): the record merged deterministically, then the lead and
                # the Article it wrote, then what this update's orientation said that the article does not carry.
                sections = entity_article.compose(prose_body, str(parsed.frontmatter.get("type", "concept")),
                                                  new_fields, article)
            elif synthesized_body and not human_edited and change.get('section_aware_synthesis'):
                # Opt-in orientation synthesis: `entity_orientation.compose` already unioned every section.
                sections = entity_body.parse_sections(strip_claims_block(synthesized_body))
            elif synthesized_body and not human_edited:
                # Legacy whole-body synthesis: its Summary and the History it adds; every other item as the
                # page had it, then the extraction's own items. The prompt is given only the description and
                # history, and a rewrite can leave an item out or rephrase it — which used to drop the new
                # facts silently and could drop old ones (G194, page quality 2026-10-09).
                sections = entity_body.adopt_rewrite(
                    entity_body.upgrade_legacy_to_v2(prose_body, str(parsed.frontmatter.get("type", "concept"))),
                    entity_body.parse_sections(strip_claims_block(synthesized_body)))
                sections = entity_body.merge_sections_fallback(sections, {**new_fields, 'summary': ''})
            elif human_edited:
                # Additive-only merge over the RAW sections (preserving every
                # human-authored line, canonical or not, verbatim). The LLM
                # synthesis rewrite is suppressed entirely — the prose-level
                # mirror of "an agent claim may not close a human claim".
                sections = entity_body.merge_sections_human_safe(
                    raw_sections, new_fields, human_edited=True
                )
            else:
                # Agent-only page with no synthesis: deterministic section merge
                # over the lifted v2 sections (unchanged behavior).
                sections = entity_body.upgrade_legacy_to_v2(
                    prose_body, str(parsed.frontmatter.get("type", "concept"))
                )
                sections = entity_body.merge_sections_fallback(sections, new_fields)
            if not human_edited and not article and not entity_article.stamped(parsed.frontmatter, raw_sections):
                sections = entity_body.bound_summary(
                    sections, previous=raw_sections.get('Summary', ''),
                    name=str(parsed.frontmatter.get('name', entity_id)),
                    entity_type=str(parsed.frontmatter.get('type', 'concept')),
                    names=[str(a) for a in parsed.frontmatter.get('aliases') or []])
            # G198: the page's pinned corrections — an edit's fixed words — are written over whatever this update
            # wrote, so Sleep never puts the old words back (Related is rebuilt below and left alone).
            sections = page_edits.apply_corrections_to_sections(parsed.frontmatter, sections)
            parsed.frontmatter["layout_version"] = 2
            if change.get(prose_owed.KEY) and not article and not human_edited:
                # Merged now, its prose written once when the run finishes (`prose_owed`): the summary's sentences
                # this merge put in Key Facts are what the writer will be given as said.
                held = prose_owed.held_sentences(
                    new_fields["summary"], sections.get("Key Facts", ""), [new_fields["name"]],
                    before=entity_body.upgrade_legacy_to_v2(
                        prose_body, str(parsed.frontmatter.get("type", "concept"))).get("Key Facts", ""))
                day = _latest_change_date(change) or (change[prose_owed.KEY].get("days") or [""])[-1]
                was = entity_body.upgrade_legacy_to_v2(prose_body, str(parsed.frontmatter.get("type", "concept")))
                prose_owed.mark(parsed.frontmatter, since=learned, update_days=change[prose_owed.KEY].get("days"),
                                said_texts=held, before=last_said, dated={
                                    line: day for title in ("Key Facts", "History")
                                    for line in run_finish.added(was.get(title, ""), sections.get(title, ""))
                                } if change[prose_owed.KEY].get("dated") else None)
            elif change.get("prose_attempted") or change.get("prose_owed_write"):
                prose_owed.clear(parsed.frontmatter)
            if change.get(run_finish.REPEATS_KEY) and not human_edited:
                # Its new facts are held against the rest once, when the run finishes (`run_finish`). A page with no fact
                # yet has nothing to repeat: its first ones are what later ones are held against.
                facts_were = entity_body.upgrade_legacy_to_v2(
                    prose_body, str(parsed.frontmatter.get("type", "concept"))).get("Key Facts", "")
                if facts_were.strip():
                    run_finish.owe_repeats(parsed.frontmatter,
                                           run_finish.added(facts_were, sections.get("Key Facts", "")))

            # Related reconciler — rebuild the ## Related block from the
            # related slug list + graph_edges.yaml so wikilinks stay in sync.
            if edges_by_entity is None:
                edges_by_entity = _edges_by_entity(memory_path)
            related_block = _reconcile_related(entity_id, parsed.frontmatter, memory_path, edges_by_entity)
            if related_block:
                sections["Related"] = related_block
            else:
                sections.pop("Related", None)

            final_body = preserve_claims_blocks(original_body, entity_body.render_sections(sections))
            # Every path now writes the extraction's exact items (the legacy rewrite's are unioned back in),
            # so each one that survives exactly keeps its source row; a rephrased one stays unrecorded.
            selected = _selected_page_inputs(new_entity, sections, parsed.frontmatter, original_body)
            if article and not human_edited:
                # Each written paragraph carries the evidence of the inputs it cites, under its exact text (G118).
                selected[section_provenance.INPUTS] = list(selected.get(section_provenance.INPUTS) or []) + list(
                    article.get("records") or [])
                # Written the day Cicada read it (the cycle's day — `learned_on` since the age rule).
                entity_article.stamp(parsed.frontmatter, entity_body.parse_sections(strip_claims_block(final_body)),
                                     written=change.get("learned_on") or str(date.today()))
            section_provenance.refresh(parsed.frontmatter, original_body, final_body, selected)
            # G118 slice 4: a bullet the fact fold took off the page keeps why, and which model judged it.
            for row in fact_fold.page_rows(change, original_body, final_body):
                decision_why.add_to_page(parsed.frontmatter, row)
            # ... and a name Stage 2's judge joined onto it keeps the judge's own why, and its model.
            for row in decision_why.join_rows(change, learned):
                decision_why.add_to_page(parsed.frontmatter, row)
            if lift and change.get("decay_params") and parsed.frontmatter.get(decay_policy.FADED_BY_AGE_KEY):
                untimed_ids = _untimed_once(untimed_ids, memory_path)
                _lift_to_repeat_floor(parsed.frontmatter, change["decay_params"], untimed_ids)
            if change.get("settle") and mentioned:
                untimed_ids = _untimed_once(untimed_ids, memory_path)
                _settle(parsed.frontmatter, change["settle"], untimed_ids)
            markdown_parser.write(filepath, parsed.frontmatter, final_body)

        elif action == "prose" and filepath.exists():
            # A page owed its prose from an earlier batch or run (`prose_owed`), written once: its record as it
            # stands, the written lead and Article over it. Nothing was said today, so no mention, source or clock
            # moves; the page is owed no more whatever the answer was.
            from api.services.claims import preserve_claims_blocks, strip_claims_block

            parsed = markdown_parser.parse(filepath)
            fm = parsed.frontmatter
            original_body = parsed.body
            prose_body = strip_claims_block(original_body)
            raw_sections = entity_body.parse_sections(prose_body)
            human_edited = _is_human_edited(fm, raw_sections)
            article = page_edits.correct_article(fm, change.get("article"))
            rewritten = change.get("synthesized_body")
            entity = change.get("entity") or {}
            page_type = str(fm.get("type", "concept"))
            if not human_edited and (article or rewritten or entity.get(fact_policy.FOLDS_KEY)):
                fields = _new_fields(fm, entity_id, entity)
                if article:
                    sections = entity_article.compose(prose_body, page_type, fields, article)
                else:
                    # `run_finish`: the Summary written once from all the run said, and the facts it said twice folded. Every
                    # other line stays as the batches left it.
                    sections = entity_body.upgrade_legacy_to_v2(prose_body, page_type)
                    if rewritten:
                        sections = entity_body.adopt_rewrite(
                            sections, entity_body.parse_sections(strip_claims_block(rewritten)))
                        sections = _without_said_in_summary(sections, fm)
                    sections = entity_body.merge_sections_fallback(sections, {**fields, "summary": ""})
                    if rewritten and not entity_article.stamped(fm, raw_sections):
                        sections = entity_body.bound_summary(
                            sections, previous=raw_sections.get("Summary", ""), name=str(fm.get("name", entity_id)),
                            entity_type=page_type, names=[str(a) for a in fm.get("aliases") or []])
                sections = page_edits.apply_corrections_to_sections(fm, sections)
                fm["layout_version"] = 2
                if edges_by_entity is None:
                    edges_by_entity = _edges_by_entity(memory_path)
                related_block = _reconcile_related(entity_id, fm, memory_path, edges_by_entity)
                if related_block:
                    sections["Related"] = related_block
                else:
                    sections.pop("Related", None)
                final_body = preserve_claims_blocks(original_body, entity_body.render_sections(sections))
                selected = _selected_page_inputs(entity, sections, fm, original_body)
                if article:
                    selected[section_provenance.INPUTS] = list(selected.get(section_provenance.INPUTS) or []) + list(
                        article.get("records") or [])
                    entity_article.stamp(fm, entity_body.parse_sections(strip_claims_block(final_body)),
                                         written=change.get("learned_on") or str(date.today()))
                section_provenance.refresh(fm, original_body, final_body, selected)
                for row in fact_fold.page_rows(change, original_body, final_body):
                    decision_why.add_to_page(fm, row)
                fm["version"] = fm.get("version", 1) + 1
            else:
                final_body = original_body
            if change.get("prose_owed_write") and not (change.get("prose_failed") and prose_owed.retry(fm)):
                prose_owed.clear(fm)
            if "repeats_left" in change:
                run_finish.settle_repeats(fm, change["repeats_left"], partly=bool(change.get("repeats_partly")))
            markdown_parser.write(filepath, fm, final_body)

        elif action in ("decay", "decay_nudge", "archive") and filepath.exists():
            parsed = markdown_parser.parse(filepath, held=False)
            on_page = dict(parsed.frontmatter)
            parsed.frontmatter["confidence"] = change.get("new_confidence", 0.0)
            if "new_status" in change:
                if change["new_status"] == "archived" and parsed.frontmatter.get("status") != "archived":
                    decision_why.add_to_page(parsed.frontmatter, change.get("why"))
                parsed.frontmatter["status"] = change["new_status"]
            # G85 §2 / Wave-1 1.1: stamp the watermark so the NEXT decay pass
            # charges only the interval elapsed since today, not the whole
            # span back to `last_referenced` again. Uses the SAME reference
            # date the decay pass computed against (falls back to the real
            # today for a change dict built outside `resolve_and_prune`).
            parsed.frontmatter["decayed_through"] = change.get("decayed_through") or str(date.today())
            if change.get(decay_policy.FADED_BY_AGE_KEY):
                parsed.frontmatter[decay_policy.FADED_BY_AGE_KEY] = change[decay_policy.FADED_BY_AGE_KEY]
            for key in change.get("clear") or ():
                parsed.frontmatter.pop(key, None)
            if decay_hold is None:
                decay_hold = decay_held.Pending(memory_path)
            if action == "decay" and _only_held(on_page, parsed.frontmatter):
                # Nothing a reader is shown moved (G171, 2026-12-08): the page is not written; its exact state is held
                # in `decay_held`, which every parse folds back in.
                decay_hold.held(entity_id, on_page, parsed.frontmatter)
                change["held"] = True
                continue
            markdown_parser.write(filepath, parsed.frontmatter, parsed.body)
            decay_hold.written(entity_id)

    if decay_hold is not None:
        decay_hold.save()
    write_progress.close()


def _only_held(on_page: dict, frontmatter: dict) -> bool:
    """A decay change a page need not be written for: only its confidence and watermark differ from the file, and the
    confidence still shows the percent the file's does, on the same side of every line (``decay_held.holdable``)."""
    rest = ("confidence", "decayed_through")
    if decay_held.number(on_page.get("confidence")) is None:
        return False
    if {k: v for k, v in on_page.items() if k not in rest} != {k: v for k, v in frontmatter.items() if k not in rest}:
        return False
    return decay_held.holdable(on_page.get("confidence"), frontmatter.get("confidence"))


# ---------- Helpers ----------


def _untimed_once(untimed_ids: frozenset[str] | None, memory_path) -> frozenset[str]:
    return untimed_ids if untimed_ids is not None else episode_time.untimed_ids(memory_path)


#: What a revived page stood at before the mention, kept only until the pass that settles the mention's gap: the
#: proven silence it charges never takes the page below it (a mention never lowers).
MENTION_FLOOR_KEY = "confidence_before_mention"


def _lift_to_repeat_floor(fm: dict, params: dict, untimed: frozenset[str]) -> None:
    """A one-off its age faded (``faded_by_age``) that an older conversation, read in a later run, makes a repeat:
    where the two conversations read in one run would have left it — the repeat floor less the live silence charged
    since its age was settled — when that is higher. Only raises, so how the imports split across runs never
    changes where a page ends."""
    if decay_policy.conversations(fm.get("source_episodes"), untimed=untimed) < 2:
        return
    if str(fm.get("status", "active")) == "dropped":
        return
    effective = decay_policy.effective(fm, alpha=params["alpha"], floor=params["floor"],
                                       tuning=params.get("tuning") or {}, untimed=untimed)
    if effective.decay_class is DecayClass.evergreen:
        return
    # Live silence from the day its age was settled to today: an archived page is never charged, so its watermark
    # stopped the day it archived and says nothing about the weeks since.
    since = date.fromisoformat(str(fm[decay_policy.FADED_BY_AGE_KEY])[:10])
    today = date.fromisoformat(params["today"])
    lifted = decay_policy.proven_floor(params["nudge"]) - effective.rate * max(0, (today - since).days) / 7.0
    if lifted <= float(fm.get("confidence", 0.0) or 0.0):
        return
    fm["confidence"] = lifted
    fm["decayed_through"] = today.isoformat()   # charged through today: the next pass charges only what follows
    fm["status"] = "archived" if lifted < params["archive"] else "decaying"


def _new_mention_day(change: dict, known: set[str], untimed: frozenset[str]) -> str | None:
    """The day the latest conversation in ``change`` that the page does not already credit was said — a re-read of
    a conversation the page holds, or a memory export entry, is no new mention. ``None`` when there is none."""
    fresh = [ep for ep in _change_source_episodes(change) if ep not in known and ep not in untimed]
    if not fresh:
        return None
    episodes = list(change.get("source_episodes") or [])
    stamps = list(change.get("source_episode_timestamps") or [])
    days: list[str] = []
    if episodes and len(stamps) == len(episodes):
        days = [d for ep, ts in zip(episodes, stamps) if ep in fresh and (d := _said_day_string(ts))]
    if days:
        return max(days)
    return decay_policy.latest_said(fresh) or _latest_change_date(change)


_STATUS_RANK = {"archived": 0, "decaying": 1, "active": 2}


def _placed_on_time(fm: dict, params: dict, untimed: frozenset[str]) -> dict | None:
    """The decay change that places a page's pending late conversation (``READ_LATE_KEY``) on its day, for a page the
    decay pass does not otherwise touch; ``None`` when it lifts nothing."""
    view = dict(fm)
    late = _extract_date_string(view.pop(decay_policy.READ_LATE_KEY, None))
    if not late:
        return None
    _revive_on_time(view, late, params, untimed)
    if view.get("confidence") == fm.get("confidence"):
        return None
    clear = [decay_policy.READ_LATE_KEY]
    if fm.get(decay_policy.FADED_BY_AGE_KEY) and not view.get(decay_policy.FADED_BY_AGE_KEY):
        clear.append(decay_policy.FADED_BY_AGE_KEY)
    out = {
        "action": "archive" if view.get("status") == "archived" else "decay",
        "new_confidence": view["confidence"], "new_status": view.get("status", "active"),
        "decayed_through": view.get("decayed_through"), "clear": clear,
    }
    if view.get(decay_policy.FADED_BY_AGE_KEY) and not fm.get(decay_policy.FADED_BY_AGE_KEY):
        out[decay_policy.FADED_BY_AGE_KEY] = view[decay_policy.FADED_BY_AGE_KEY]
    return out


def _clear_correction_archive(fm: dict) -> None:
    """G104 slice 3 (T3): a page whose conversation was corrected and was archived for it (`revision_cascade`) that a later
    real mention brings back is no longer archived by that correction: its stamp and ``removed_at`` go."""
    if fm.get("status") != "archived" and isinstance(fm.get("archived_by"), dict):
        fm.pop("archived_by", None)
        fm.pop("removed_at", None)


def _revive_on_time(fm: dict, said: str, params: dict, untimed: frozenset[str]) -> None:
    """A conversation said before the page's watermark and read late counts as if Cicada had read it the day it was
    said (owner 2026-10-16): revived that day to ``RECOVERY_CONFIDENCE`` and charged the silence since
    (``decay_policy.on_time``) — through the watermark plus at most one pass of live silence for a live page (the next
    pass charges the rest), through today for an archived one (its watermark stopped the day it archived). Only
    raises: a mention never lowers, and a mention from long ago leaves the page where its age puts it. A page the lift leaves below the question line,
    heard late, is ``faded_by_age`` — never asked; one it takes back above the line is asked like any page."""
    status = str(fm.get("status", "active"))
    if status not in _STATUS_RANK:
        return   # dropped (the person dismissed it) or unknown: never resurfaced
    effective = decay_policy.effective(fm, alpha=params["alpha"], floor=params["floor"],
                                       tuning=params.get("tuning") or {}, untimed=untimed)
    if effective.decay_class is DecayClass.evergreen or effective.rate <= 0:
        return
    archived = status == "archived"
    # Through today for an archived page (its watermark stopped the day it archived, so it is never the measure);
    # otherwise the watermark plus at most one pass of live silence (ruling 1), which is what this pass charges.
    through = params["today"] if archived else decay_policy.through_day(
        _extract_date_string(fm.get("decayed_through")), params["today"], MAX_DECAY_DAYS_PER_CYCLE).isoformat()
    lifted = decay_policy.on_time(
        RECOVERY_CONFIDENCE, effective.rate, said, _extract_date_string(fm.get("learned_on")), through,
        conversations=decay_policy.conversations(fm.get("source_episodes"), untimed=untimed),
        nudge_threshold=params["nudge"])
    if lifted is None or lifted <= float(fm.get("confidence", 0.0) or 0.0):
        return
    fm["confidence"] = lifted
    fm["decayed_through"] = through   # charged through here: the next pass charges only what follows
    landed = "active" if lifted >= params["nudge"] else "decaying" if lifted >= params["archive"] else "archived"
    if _STATUS_RANK[landed] > _STATUS_RANK[status]:
        fm["status"] = landed
        _clear_correction_archive(fm)
    if lifted >= params["nudge"]:
        fm.pop(decay_policy.FADED_BY_AGE_KEY, None)   # back above the line on the person's words: asked like any page
    elif decay_policy.heard_late(said, params["today"]):
        fm.setdefault(decay_policy.FADED_BY_AGE_KEY, params["today"])   # its age carried it below: fades quietly


def _settle(fm: dict, params: dict, untimed: frozenset[str]) -> None:
    """Charge a page this decay pass created or referenced the silence its mentions prove (last said ->
    ``learned_on``) — the same arithmetic as the unreferenced-page loop in :func:`resolve_and_prune`, on the page as
    merged. Its live clock starts today, so nothing past ``learned_on`` is charged. Proven silence floors just under
    the question line for a page heard in 2+ conversations (``decay_policy.charge``). Asks nothing; a page heard late
    that it leaves below 0.4 is marked ``faded_by_age`` and fades and archives quietly from here."""
    at_least = fm.pop(MENTION_FLOOR_KEY, None)   # used here once, or never: it never outlives this pass
    late = _extract_date_string(fm.pop(decay_policy.READ_LATE_KEY, None))
    if late:
        _revive_on_time(fm, late, params, untimed)   # a conversation read late, placed on the day it was said
    if str(fm.get("status", "active")) in ("archived", "dropped"):
        return
    effective = decay_policy.effective(fm, alpha=params["alpha"], floor=params["floor"],
                                       tuning=params.get("tuning") or {}, untimed=untimed)
    if effective.decay_class is DecayClass.evergreen or effective.rate <= 0:
        return
    owed = decay_policy.silence(
        _extract_date_string(fm.get("last_referenced")), _extract_date_string(fm.get("decayed_through")),
        _extract_date_string(fm.get("learned_on")), date.fromisoformat(params["today"]), 0)
    if owed is None or owed.days <= 0:
        return
    confidence = decay_policy.charge(
        float(fm.get("confidence", 0.5) or 0.0), effective.rate, owed, nudge_threshold=params["nudge"],
        conversations=decay_policy.conversations(fm.get("source_episodes"), untimed=untimed),
        at_least=at_least)
    fm["confidence"] = confidence
    if confidence < params["nudge"] and decay_policy.heard_late(
            _extract_date_string(fm.get("last_referenced")), _extract_date_string(fm.get("learned_on"))):
        fm.setdefault(decay_policy.FADED_BY_AGE_KEY, params["today"])   # fades quietly from here
    fm["decayed_through"] = owed.watermark.isoformat()
    if confidence < params["archive"]:
        decision_why.add_to_page(fm, decision_why.archive_rule(
            last_said=fm.get("last_referenced"), confidence=confidence, threshold=params["archive"],
            at=params["today"]))
        fm["status"] = "archived"
    elif confidence < params["nudge"]:
        fm["status"] = "decaying"


def _selected_page_inputs(entity: dict, sections: dict[str, str],
                          frontmatter: dict | None = None, original_body: str = '') -> dict:
    """Follow exact input text to the one item the bounded writer retained.

    Same-name resolution may move Summary to facts; bounded composition may
    retain that text as Summary instead. Reuse the existing exact carry helper,
    never invent a source or recertify rephrased/uninstrumented text.
    """
    scanned = section_provenance.scan(entity_body.render_sections(sections))
    selected = {
        'summary': next((i.text for i in scanned.get('summary', []) if not i.ambiguous), ''),
        'key_facts': [i.text for i in scanned.get('key_facts', []) if not i.ambiguous],
    }
    # Only currently matched old guards can follow an exact item between the
    # two supported sections. Unmatched/unknown records never enter this map.
    old_records = []
    matched = section_provenance.matched(frontmatter or {}, original_body)
    for field in ('summary', 'key_facts'):
        for item in section_provenance.scan(original_body).get(field, []):
            proof = matched.get(field, {}).get(item.key)
            if proof and not item.ambiguous:
                old_records.append({'field': field, 'text': item.text,
                                    'evidence': [ev.to_dict() for ev in proof[1]]})
    try:
        selected[section_provenance.INPUTS] = section_provenance.merge_selected(
            {section_provenance.INPUTS: old_records}, entity, selected)
    except (KeyError, TypeError, ValueError, AttributeError):
        selected[section_provenance.INPUTS] = section_provenance.merge_selected(
            {section_provenance.INPUTS: old_records}, {}, selected)
    selected[section_provenance.INPUTS] = list(selected[section_provenance.INPUTS]) + _split_fact_inputs(
        entity, selected, old_records, original_body)
    selected[section_provenance.FOLDS] = dict(entity.get(section_provenance.FOLDS) or {})
    return selected


def _split_fact_inputs(entity: dict, selected: dict, old_records: list[dict], original_body: str) -> list[dict]:
    """G104 slice 2 (2026-11-04): a Key Fact this write split off an orientation (`entity_body.retain_orientation`,
    `merge_sections_fallback`'s displaced sentences) carries the source rows of the orientation it was cut from — the
    incoming summary/description (its conversation and body hash, `section_provenance.attach`) or the page's old
    Summary (its matched rows) — when its words are a contiguous part of that text. Only a fact NEW in this write: a
    Key Fact the page already held keeps whatever rows it had (none, for one written before this rule), never
    recertified from a later conversation that happens to repeat it."""
    def norm(text: str) -> str:
        return entity_body._normalize_fact(text)

    on_page = {norm(i.text) for i in section_provenance.scan(original_body or '').get('key_facts', [])}
    exact = {norm(r['text']) for r in selected.get(section_provenance.INPUTS) or [] if r.get('field') == 'key_facts'}
    sources = [r for r in [*(entity.get(section_provenance.INPUTS) or []), *old_records]
               if isinstance(r, dict) and r.get('field') in ('summary', 'description') and r.get('evidence')
               and str(r.get('text') or '').strip()]
    out = []
    for fact in selected.get('key_facts') or []:
        key = norm(fact)
        if not key or key in on_page or key in exact:
            continue
        rows: dict = {}
        for record in sources:
            if key in norm(record['text']):
                for ev in record['evidence']:
                    rows.setdefault(tuple(sorted(ev.items())), ev)
        if rows:
            out.append({'field': 'key_facts', 'text': fact, 'evidence': list(rows.values())})
    return out


def _is_human_edited(frontmatter: dict, sections: dict[str, str]) -> bool:
    """Detect a page the human authored/edited (rule 3c, §8).

    A page is treated as human-edited when EITHER the frontmatter carries an
    explicit ``human_edited: true`` flag (set by the manual-edit / companion-app
    write path) OR the lifted body contains a non-canonical hand-added H2 section
    (a heading the agent pipeline never emits). On such a page the agent merge is
    additive-only and the LLM synthesis rewrite is suppressed.
    """
    return entity_body.has_human_prose(frontmatter or {}, sections or {})


def _entity_summary(entity: dict) -> str:
    """The extractor's v2 output uses `summary`; older payloads use `description`."""
    return str(entity.get("summary") or entity.get("description") or "").strip()


def _edges_by_entity(memory_path) -> dict[str, list[dict]]:
    """``graph_edges.yaml`` as each entity's edges, in file order: its own as written, an inbound one mirrored so the
    block reads naturally (a self-loop counts once, as its own). ``{}`` without a file, or when any row cannot be read
    — the per-entity read this replaces dropped every edge then too."""
    edges_file = Path(memory_path) / "graph_edges.yaml"
    by_entity: dict[str, list[dict]] = {}
    if not edges_file.exists():
        return by_entity
    try:
        data = markdown_parser.load_yaml_file(edges_file) or {}
        for edge in data.get("edges", []) or []:
            source, target = edge.get("source"), edge.get("target")
            if isinstance(source, str):
                by_entity.setdefault(source, []).append(edge)
            if isinstance(target, str) and target != source:
                by_entity.setdefault(target, []).append({
                    "source": target, "target": edge.get("source", ""), "label": edge.get("label", ""),
                    "mirrored": True, **({"claim_id": edge["claim_id"]}
                                         if edge.get("claim_id") else {}),
                })
    except Exception:
        return {}
    return by_entity


def _reconcile_related(entity_id: str, frontmatter: dict, memory_path, edges_by_entity: dict[str, list[dict]],
                       own_claims: list | None = None, reads: dict | None = None) -> str:
    """Rebuild the ``## Related`` block from `related` slugs + graph_edges.yaml.

    ``own_claims``: the page's claims as about to be written (the claim pipeline's); by default, as on disk.
    ``reads``: a pass's own memo of what each linked page gave (name, type, fence claims), keyed on the file's stamp, so
    a pass that refreshes many pages reads each neighbour once per version of it (the claim pipeline's decay batch:
    ~1,400 refreshes reading ~10,000 neighbour fences, 2026-12-07). Read only, never edited.

    Related is a derived view — graph_edges.yaml is canonical, read once per write pass (:func:`_edges_by_entity`).
    Display names are read only for the ids actually referenced, so per-entity cost stays proportional to its degree.
    """
    memory_path = Path(memory_path)
    related_slugs = frontmatter.get("related", []) or []
    edges = list(edges_by_entity.get(entity_id, ()))

    referenced = {str(e.get("target", "")) for e in edges} | {str(s) for s in related_slugs}
    mirrored_from = {str(e.get("target", "")) for e in edges if e.get("mirrored")}
    id_to_name: dict[str, str] = {}
    id_to_type: dict[str, str] = {}
    claims_by_page: dict[str, list] = {}
    entities_dir = memory_path / "entities"
    for ref in referenced:
        if not ref:
            continue
        filepath = entities_dir / f"{ref}.md"
        if not filepath.exists():
            continue
        try:
            name, kind, ref_claims = _linked_page(filepath, ref, ref in mirrored_from, reads)
            id_to_name[ref] = name
            id_to_type[ref] = kind
            if ref in mirrored_from:   # an inbound edge's claims are on the page it starts from
                claims_by_page[ref] = ref_claims
        except Exception:
            continue
    own = entities_dir / f"{entity_id}.md"
    try:
        claims_by_page[entity_id] = (list(own_claims) if own_claims is not None
                                     else _claims_of(own) if own.exists() else [])
    except Exception:  # noqa: BLE001 - an unreadable page labels its links as the edges say
        claims_by_page[entity_id] = []

    # Drop dangling references — an edge to a deleted entity shouldn't render.
    edges = [e for e in edges if str(e.get("target", "")) in id_to_name]
    related_slugs = [s for s in related_slugs if str(s) in id_to_name]
    try:   # the bank's own vocabulary decides which labels are facts (`entity_body.relation_family`)
        from api.services import predicates
        normalize = predicates.load_normalizer(memory_path)
    except Exception:  # noqa: BLE001 - no map: the seed's synonyms
        normalize = None
    edges = related_edges(entity_id, edges, claims_by_page, normalize)
    return entity_body.render_related(related_slugs, edges, id_to_name, id_to_type, normalize)


def refresh_related(entity_id: str, frontmatter: dict, body: str, memory_path, edges_by_entity: dict[str, list[dict]],
                    claims: list, *, reads: dict | None = None) -> str:
    """``body`` with its ``## Related`` block named by ``claims`` — the claim pipeline's write, after Stage 3 closed or
    opened a belief (2026-10-23): the page's Related is rebuilt at Stage 5, before this batch's claims exist, so a job
    left or a tool dropped would read as current until the page's next write. Every other byte is kept; a page with no
    Related section, or a block that would come out empty, is left as it is."""
    from api.services.hub_pages import RELATED_SECTION_RE

    match = RELATED_SECTION_RE.search(body)
    if match is None:
        return body
    block = _reconcile_related(entity_id, frontmatter, memory_path, edges_by_entity, own_claims=claims, reads=reads)
    if not block.strip() or block.strip() == match.group("block").strip():
        return body
    return body[:match.start("block")] + block.strip("\n") + "\n\n" + body[match.end("block"):].lstrip("\n")


def _linked_page(filepath: Path, ref: str, with_claims: bool, reads: dict | None) -> tuple[str, str, list | None]:
    """A linked page's display name, type and (when asked) its claims, as on disk now: every claim, its ledger's too
    (``claim_reads.page_claims``). The fence alone moved with every write that spilled a page's oldest lines into its
    ledger, so a label changed night to night with no fact changed (#1327's replay, 13 Dec)."""
    key = stamp = None
    if reads is not None:
        try:
            st = filepath.stat()
            key, stamp = os.fspath(filepath), (st.st_ino, st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        hit = reads.get(key) if key is not None else None
        if hit is not None and hit[0] == stamp and (hit[3] is not None or not with_claims):
            return hit[1], hit[2], hit[3]
    # The name and type: the header alone, read once per version of the page (`bank_index`). Parsed here, a page with
    # 4,000 links read 4,000 files at every write (speed win 1, 2026-12-22).
    page = bank_index.file(filepath.parent.parent, filepath.parent.name, filepath.name)
    if page is None:
        raise ValueError("a linked page could not be read")
    fm = page.frontmatter or {}
    name, kind = str(fm.get("name", ref.replace("-", " ").title())), str(fm.get("type") or "")
    found = _claims_of(filepath) if with_claims else None
    if key is not None:
        reads[key] = (stamp, name, kind, found)
    return name, kind, found


def _claims_of(filepath: Path) -> list:
    """Every claim of the page at ``filepath``, its ledger's included; ``[]`` for a page that cannot be read."""
    from api.services import claim_reads

    try:
        return claim_reads.page_claims(filepath) or []
    except Exception:  # noqa: BLE001 - a page that cannot be read says nothing about a link
        return []


def _page_claims(body: str) -> list:
    from api.services.claims import parse_claims

    try:
        return parse_claims(body or "")
    except Exception:  # noqa: BLE001 - a fence that cannot be read says nothing about a link
        return []


def related_edges(entity_id: str, edges: list[dict], claims_by_page: dict[str, list], normalize=None) -> list[dict]:
    """One edge per linked page, labelled by what is true now (benchmarks/newuser, 2026-10-23).

    ``graph_edges.yaml`` keeps every relationship ever extracted and never closes one, so the first edge to a page used
    to name the link for good: the person's page read "<old employer> — works at" and "<new employer> — interviewing
    with" after the job changed. Each label is read against the claims on the page the edge starts from (this page's,
    or the other page's for an inbound edge) with the same object and predicate (the label normalized):

    * a label an open claim backs is current — the newest said (``valid_from``) names the link;
    * with none current, the first label no claim speaks to, as before;
    * a link whose every label's claims are closed keeps its first label, marked "(until <day>)", after the rest.

    Never drops a link and reads no model; a page with no claims renders as it did. Confidence plays no part."""
    from api.services.claims import is_current, is_event, is_record

    def norm(label: str) -> str:
        text = " ".join(str(label or "").replace("-", " ").split()).lower()
        try:
            return (normalize or entity_body._seed_normalize)(text)
        except Exception:  # noqa: BLE001 - a map that cannot be read: the label as written
            return text

    # Each page's claims by object, built once (perf 2026-10-24): every edge used to scan its source page's whole
    # fence, so the owner page — thousands of links, thousands of claims — cost edges × claims on every write.
    by_object: dict[str, dict[str, list]] = {}

    def about(source: str, other: str) -> list:
        index = by_object.get(source)
        if index is None:
            index = by_object[source] = {}
            for c in claims_by_page.get(source, ()):
                index.setdefault(c.object, []).append(c)
        return index.get(other, [])

    def state(edge: dict) -> tuple[str, str]:
        mirrored = bool(edge.get("mirrored"))
        source = str(edge.get("target", "")) if mirrored else entity_id
        other = entity_id if mirrored else str(edge.get("target", ""))
        predicate = norm(edge.get("label", ""))
        names = {predicate, "-".join(predicate.split())}
        # An event is born closed and a withdrawal record is no belief: neither says a link ended (R-PJ3).
        found = [c for c in about(source, other) if (c.subject or source) == source
                 and (c.predicate in names or c.id == edge.get("claim_id")) and not is_event(c) and not is_record(c)]
        live = [c for c in found if is_current(c)]
        if live:
            return "open", max(str(c.valid_from or "") for c in live)
        if found:
            return "ended", max(str(c.valid_to or "") for c in found)
        return "unknown", ""   # no claim read speaks to it (none written, or past the fence in a ledger)

    by_target: dict[str, list[tuple[dict, str, str]]] = {}
    for edge in edges or []:
        target = str(edge.get("target", "")).strip()
        if not target:
            continue
        rows = by_target.setdefault(target, [])
        if str(edge.get("label", "")).strip():
            rows.append((edge, *state(edge)))
    current, ended = [], []
    for target, rows in by_target.items():
        live = [r for r in rows if r[1] == "open"]
        unknown = [r for r in rows if r[1] == "unknown"]
        if not rows:
            current.append({"source": entity_id, "target": target, "label": ""})
        elif live:
            edge = max(live, key=lambda r: r[2])[0]   # the newest said; a tie keeps the earliest written
            current.append({"source": entity_id, "target": target, "label": edge.get("label", "")})
        elif unknown:
            current.append({"source": entity_id, "target": target, "label": unknown[0][0].get("label", "")})
        else:
            edge, _state, day = rows[0]
            label = str(edge.get("label", "")).strip()
            ended.append({"source": entity_id, "target": target, "ended": True,
                          "label": f"{label} (until {day[:10]})" if day else label})
    return current + ended


def _change_source_episodes(change: dict) -> list[str]:
    episodes = list(change.get("source_episodes", []) or [])
    fallback = change.get("source_episode", "")
    if fallback and fallback not in episodes:
        episodes.append(fallback)
    return [ep for ep in episodes if ep]


def _extract_date_string(value: str | None) -> str | None:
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


def _said_day_string(stamp) -> str | None:
    """A conversation's stored ``timestamp`` as the day it was said in the person's zone (``source_dates.stamp_day``,
    ruling 34) — never the first ten characters of a UTC stamp, which dated words said just after local midnight a day
    early. A page's ``created`` and ``last_referenced`` (and so where decay counts from) take their day from here;
    the decay arithmetic itself is unchanged. ``None`` when unreadable."""
    day = source_dates.stamp_day(stamp) if stamp else None
    return day.isoformat() if day is not None else None


def _latest_change_date(change: dict) -> str | None:
    dates = [
        _said_day_string(ts)
        for ts in list(change.get("source_episode_timestamps", []) or [])
    ]
    fallback = _said_day_string(change.get("source_episode_timestamp"))
    if fallback:
        dates.append(fallback)
    dates = [d for d in dates if d]
    return max(dates) if dates else None


def _change_dates(change: dict) -> list[str]:
    """Every distinct day the change's information was said, oldest first (G194 A1).

    Stage 1's per-conversation days (``source_episode_days``: the timestamp, else the episode id's date) come first;
    the stored timestamps cover a change built without them. Prompt-only: ``last_referenced``/``created`` still
    come from the timestamps alone (``_latest_change_date``)."""
    dates = [_extract_date_string(d) for d in list(change.get("source_episode_days", []) or [])]
    dates += [_said_day_string(ts) for ts in list(change.get("source_episode_timestamps", []) or [])]
    dates.append(_said_day_string(change.get("source_episode_timestamp")))
    return sorted({d for d in dates if d})


def _days_line(days) -> str:
    """Days for a prompt line, oldest first; ``unknown`` when none is known."""
    known = sorted({source_dates.describe(d) for d in days} - {"unknown"})
    return ", ".join(known) if known else "unknown"


def _earliest_change_date(change: dict) -> str | None:
    dates = [
        _said_day_string(ts)
        for ts in list(change.get("source_episode_timestamps", []) or [])
    ]
    fallback = _said_day_string(change.get("source_episode_timestamp"))
    if fallback:
        dates.append(fallback)
    dates = [d for d in dates if d]
    return min(dates) if dates else None


def _max_date(left: str | None, right: str | None) -> str | None:
    candidates = [c for c in (left, right) if c]
    return max(candidates) if candidates else None


# The merge prompt in two messages (2026-10-16 perf): the fixed rules as the system message — the same bytes every
# call, so an engine's prompt cache serves them — and the page and its new information as the user message.
# Perf report 2026-10-24, item 2: the merge asks only for what is kept. It used to rewrite the whole body (~3k output
# tokens a call), and only its Summary and the History lines it added were ever kept (`entity_body.adopt_rewrite`).
# Every other section is carried by code, so the answer is the Summary and the new History lines, as JSON.
_SYNTHESIS_RULES = """You are updating an entity page in a personal knowledge graph. The page reads like a short wiki article about this thing as it figures in the person's life. Code keeps every section of the page as it is except two: you write the page's new Summary and the History lines the new information adds.

INSTRUCTIONS:
1. `summary`: one paragraph, 1-3 sentences, at most 600 characters: what it is, what it is to the person (built it, uses it, works with them, is deciding about it) and where it stands as of the latest dated information. Introduce the thing once: never a second sentence that says again what it is. Resolve contradictions by preferring the information with the LATER DATE (under DATES), not whichever was read last. When the new information is dated earlier than the existing page, it never replaces the page's later statements. Details belong in the page's Key Facts, not in the summary.
2. `history`: the new dated entries, each one line "YYYY-MM-DD: what happened", in chronological order. Never an entry the existing page's History already says, in any words. If a new fact contradicts an older fact, the summary takes the latest dated state and the earlier fact becomes a history entry (e.g., "2026-03-15: Previously used Postgres, switched to SQLite"). An empty list when nothing new happened.
3. Keep a wikilink ([[Entity Name]]) exactly as the existing body writes it when you name that thing.
4. Preserve specific details: dates, names, numbers.
5. If the new information implies a change over time but the extraction did not provide an explicit dated history entry, you may use the source episode date as the fallback date for that change.
6. Write as of when things were said, never as of today. A statement known only from conversations dated more than 90 days before today names its month and year ("In February 2025, …") and is never presented as current. Plans, intentions and states of mind ("considering", "planning", "interested in", "wants", "hopes") always name the month and year they were stated. Keep every date already written on the page. Never write "currently", "now", "recently", "this week" or "soon".

SUMMARY LENGTH (by entity type): skill 1 sentence; person, tool, concept, location 1-2 sentences; project, company 2-3 sentences.

Respond with JSON only: {"summary": "the new summary paragraph", "history": ["YYYY-MM-DD: what happened"]}"""

_SYNTHESIS_INPUT = """ENTITY: {entity_name} (type: {entity_type})

EXISTING PAGE BODY:
{existing_body}

NEW INFORMATION TO INTEGRATE:
Description: {new_description}
New history entries (JSON): {new_history}
Source episode date: {source_reference_date}

DATES (when things were said, and when this is being written):
Today: {today}
The existing page was last mentioned in a conversation dated: {page_last_referenced}
The new information comes from conversation(s) dated: {source_dates}"""


def _owner_line(name: str | None) -> str:
    """G169 — the synthesis prompt's line naming the bank's owner (the same
    convention as Stage 1's ``entity_extractor.owner_block``); empty without an
    owner page."""
    if not name:
        return ""
    from api.services.owner_identity import self_reference_list

    return (
        f'\n\nTHE OWNER: this memory belongs to "{name}". Wherever the existing body or the new information '
        f'means them by {self_reference_list()}, write "{name}".'
    )


#: A page write's reasoning (the article, the orientation summary, the older synthesis): off, as Stage 1's reading and
#: Stage 2's judges (``entity_resolver``), which the plan turns into ``--effort low`` and a key into effort low (R-E11).
#: Without it the model thought at its own default level: 2,080 output tokens a write on Sonnet, the larger part of
#: them reasoning, and page writes were half of Sleep's spend (token run, 2026-12-06).
MERGE_EXTRA_BODY = {"reasoning": {"enabled": False}}


async def _synthesize_entity_update(
    entity_name: str,
    entity_type: str,
    existing_body: str,
    new_description: str,
    new_history_entries: list[dict],
    source_reference_date: str | None,
    settings: Settings,
    *,
    page_last_referenced: str | None = None,
    source_dates_seen: list[str] | None = None,
    today: str | None = None,
    new_fields: dict | None = None,
    stage: str = "merge",
    summary_only: bool = False,
) -> str | None:
    """Call the LLM to merge an existing entity body with new extraction info.

    G194 A1: the prompt also carries today, the day the page was last mentioned and every day the new information was
    said, so "newer" means a later date rather than a later read, and old material is written as of its own date.
    A missing day reads ``unknown`` — never guessed. Prompt guidance only; what is written is unchanged.

    ``summary_only`` (`_owed_job`): the older merge whatever the synthesis switch says."""
    from api.services.claims import strip_claims_block
    from api.services import entity_orientation

    if getattr(settings, 'summary_synthesis_enabled', False) and not summary_only:
        fields = dict(new_fields or {'summary': new_description, 'history_entries': new_history_entries})
        fields.update(name=entity_name, type=entity_type)
        data = entity_orientation.context(
            existing_body, name=entity_name, entity_type=entity_type, fields=fields,
            today=today or date.today().isoformat(),
            source_dates=source_dates_seen or ([source_reference_date] if source_reference_date else []),
            orientation=True)
        try:
            from api.services import owner_identity
            data['owner_instruction'] = _owner_line(owner_identity.owner_name(
                getattr(settings, 'memory_path', None), settings))
        except Exception:  # a missing owner costs the instruction, never the update
            pass
        prompt = entity_orientation.bounded_prompt(data)
        if prompt is None:
            return None
        completion = _litellm().acompletion
        llm_fn = resolve_llm_fn(settings, model=settings.effective_consolidation_model,
                                completion=completion, stage=stage)
        response = await llm_fn(messages=[{'role': 'user', 'content': prompt}], extra_body=MERGE_EXTRA_BODY)
        try:
            result = json.loads(response.choices[0].message.content or '')
        except (ValueError, TypeError):
            return None
        summary = result.get('summary') if isinstance(result, dict) else None
        if not entity_orientation.valid_summary(summary):
            return None
        restated = entity_orientation.restated_facts(fields, result.get('restated'), summary, existing_body)
        covered = entity_orientation.covered_sentences(existing_body, fields, result.get('covered'), summary)
        if restated or covered:
            logger.debug(f"Synthesis: {len(restated)} incoming fact(s) and {len(covered)} replaced orientation "
                         "sentence(s) restate the page and were not added")
        body = entity_orientation.compose(existing_body, fields, summary, restated=restated, covered=covered)
        from api.services import engine_identity

        plan_ids = await engine_identity.aidentities(settings)
        return engine_identity.scrub_lines(body, f"{existing_body}\n{prompt}", plan_ids) if plan_ids else body

    existing_body = strip_claims_block(existing_body)
    if not existing_body.strip() and not new_description.strip():
        return None

    prompt = _SYNTHESIS_INPUT.format(
        entity_name=entity_name,
        entity_type=entity_type,
        existing_body=existing_body[:6000] or "(empty)",
        new_description=new_description or "(none)",
        new_history=json.dumps(new_history_entries) if new_history_entries else "[]",
        source_reference_date=source_reference_date or "unknown",
        today=source_dates.describe(today or date.today()),
        page_last_referenced=source_dates.describe(page_last_referenced),
        source_dates=_days_line(source_dates_seen or ([source_reference_date] if source_reference_date else [])),
    )
    try:
        from api.services import owner_identity

        prompt += _owner_line(owner_identity.owner_name(getattr(settings, "memory_path", None), settings))
    except Exception:  # noqa: BLE001 - a missing name costs the line, never the merge
        pass
    # Route through the provider factory (CQA-H3) so llm_mode="local" (ollama)
    # and consolidation_model overrides apply uniformly here too. completion
    # stays litellm.acompletion, so this is still awaited exactly as before.
    completion = _litellm().acompletion
    llm_fn = resolve_llm_fn(
        settings, model=settings.effective_consolidation_model,
        completion=completion, stage=stage,
    )
    response = await llm_fn(
        messages=[{"role": "system", "content": _SYNTHESIS_RULES}, {"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        extra_body=MERGE_EXTRA_BODY,
    )
    body = _body_from_answer(response.choices[0].message.content or "", existing_body)
    if not body:
        return None
    from api.services import engine_identity

    # Perf report 2026-10-24, item 1: never the plan account's identity unless what the model was given says it.
    plan_ids = await engine_identity.aidentities(settings)
    return engine_identity.scrub_lines(body, f"{existing_body}\n{prompt}", plan_ids) if plan_ids else body


def _body_from_answer(raw: str, existing_body: str) -> str | None:
    """The merge's answer as the page body every caller already takes: the existing page with the answer's Summary
    and its new History lines, every other section exactly as it was (``entity_body.adopt_rewrite``). An answer that
    is not the JSON shape is read as a whole body, as the merge was before it asked for parts."""
    from api.services import entity_body

    text = (raw or "").strip()
    parsed = json_parse.parse_json_object_or(text, {}) if "{" in text else None
    if not isinstance(parsed, dict) or not ({"summary", "history"} & parsed.keys()):
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("markdown"):
                text = text[len("markdown"):]
            text = text.strip()
        return text or None
    summary = parsed.get("summary")
    summary = " ".join(summary.split()) if isinstance(summary, str) else ""
    lines: list[str] = []
    for item in parsed.get("history") if isinstance(parsed.get("history"), list) else []:
        if isinstance(item, dict):
            day, event = str(item.get("date") or "").strip(), str(item.get("event") or "").strip()
            line = f"{day}: {event}" if day and event else event
        else:
            line = str(item or "").strip()
            line = line[2:].strip() if line.startswith(("- ", "* ")) else line
        line = " ".join(line.split())
        if line:
            lines.append(line)
    if not summary and not lines:
        return None
    # Every section as the page has it, a hand-written one included (the old prompt's "keep any other section exactly
    # as it is"); lead prose before the first heading is the Summary's, as `upgrade_legacy_to_v2` reads it.
    sections = entity_body.parse_sections(existing_body)
    lead = (sections.pop("", "") or "").strip()
    if lead:
        sections["Summary"] = "\n\n".join(p for p in (lead, (sections.get("Summary") or "").strip()) if p)
    sections = entity_body.adopt_rewrite(sections, {"Summary": summary,
                                                    "History": entity_body._bullets_block(lines)})
    return entity_body.render_sections(sections) or None
