"""Facts with no class get one, by themselves (ROR-129, ruling 94; owner 2026-12-02: "the robust way").

A fact has its own relevance apart from its page (`decay_policy.fact_class`). Stage 1 classes every fact it writes
(`entity_extractor`'s FACT CLASS), so a new memory needs nothing more. A fact written before that, or by a writer with no
model (an agent's claim, an import), has none, and on a page that never fades (the owner's, a pinned one) a fact with none
never fades either (`fact_class`: unread). This reads those facts, asks the model for a class each with **the same rule
Stage 1 has** (in whatever language the fact is in, judged by what it means, no word list), writes the answers, and in
the same write charges each newly classed fact the silence its own conversations prove (`age_recompute.charge_proven`:
from when it was last said to the day Cicada read it), so it fades by its real age and not from the day it was read.

**A standing Sleep step** (:func:`run_tail`, after the night's reads, outside the drain's batches): on every bank, so an
older memory migrates by itself on update and a new one picks up what other writers leave. Bounded per run
(:data:`CALLS_PER_RUN`); what is left waits for the next run, so an interrupted run resumes where it stopped. Idempotent:
a fact read once carries ``class_by: model`` and is never asked again; one the answer gave no class is read too, with
none, like Stage 1's (counted ``unanswered``: the default, ``active``). Each run is ONE commit (trigger ``sleep/fact-classes``)
authored by the model that answered: the commit is the undo.

**Engine (owner 2026-12-02):** a plan, never a metered key without consent. Sleep's own engine when it is a plan or a
local model; else the person's Claude plan beside it (`engine_select.claude_plan_beside`); a scheduled run reaches a plan
only through ruling 4b's switch. With only a metered key the step is skipped, said in words (``metered_only``), and the
facts keep not fading. ``api.scripts.read_fact_classes`` is the report: the dry run prints the facts, calls, tokens,
engine and estimated cost; ``--apply`` runs the same read now, and only it may use a key, by name (``--allow-metered``).

Which facts: open, non-event facts with no class of their own, on an evergreen page that is not media. Every other page's
facts fade by their page's class all along. Never a fact the person set (``class_by: user``) or one already read. Many
facts a call (:data:`BATCH_FACTS`). Counts only in logs and reports, never a page name or a word of the bank.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from loguru import logger

from api.services import claim_watermarks
from api.services import (
    claims, claims_ledger, conflict_resolver, decay_policy, git_service, json_parse, markdown_parser,
    page_lock, write_admission,
)
from api.services.claim_reconciler import open_
from api.services.claims import Claim, is_event
from api.services.page_article_rebuild import EngineRefused, SleepRunning, _page_failure

TRIGGER = "maintenance/fact-classes"
SLEEP_TRIGGER = "sleep/fact-classes"
#: Calls one Sleep run makes at most: a memory of ~10,000 unread facts (measured: 9,414 on one page, 157 calls) is read
#: in one run; a larger one finishes over the next runs.
CALLS_PER_RUN = 200
#: Facts in one call. Small enough that a malformed answer loses little, large enough that 8,000 facts are ~140 calls.
BATCH_FACTS = 60
CLASSES = ("evergreen", "durable", "active", "volatile")
#: An engine failure this many calls in a row ends the run (the answers so far are kept).
MAX_FAILURES_IN_A_ROW = 3
#: Estimated output tokens a fact's answer takes, and the fixed tokens a call carries (our prompt plus the plan CLI's own).
#: Measured 2026-11-07 on the Claude plan at its small model, 224 facts in 4 calls: 9,379 in, 5,525 out. A metered key
#: carries less per call, so the estimate there is an upper bound.
OUTPUT_TOKENS_PER_FACT = 25
PROMPT_TOKENS = 1250

#: The class rule — the same words as Stage 1's FACT CLASS (`entity_extractor`); a test keeps them equal.
RULE = """\
- evergreen: true for life once true (who someone's parent or sibling is, where they were born or grew up, their
  legal name, an allergy), and a finished milestone of their life story, the kind a biography or CV keeps, because
  what happened stays true (a school or degree they completed, something they founded, a job or internship they held,
  a prize they won, a city they lived in, a background they have). Use it only when you are sure; the person can undo
  it.
- durable: long-lived but can change (a current role, home or course of study, a friendship, a lasting skill or
  taste).
- active: the default.
- volatile: a one-off or in-flight thing (a question asked, a plan, a balance, a debt, a price, today's task, and a
  finished everyday act: a message sent, a bug found, a file exported, a call or meeting held)."""

SYSTEM = f"""You sort the facts a person's memory holds into how long each stays true. Judge each by what it means, in \
whatever language it is written, never by a particular word in it.

{RULE}

When unsure, answer active.

Each fact is shown as: number. what it says (when it was said). Answer ONLY with JSON of this shape, covering every \
number, no other text:
{{"classes": {{"1": "active", "2": "evergreen"}}}}"""


@dataclass
class Fact:
    n: int               # its number in its call
    page: str            # the page's file stem
    claim_id: str
    text: str


@dataclass
class Batch:
    facts: list[Fact]
    heading: str
    answers: dict = field(default_factory=dict)   # claim id -> class
    attempted: bool = False
    returned: bool = False        # the call answered (a failed or stopped one left its facts unasked, not unanswered)


@dataclass
class Survey:
    """Counts only — never a name, a path or a word of the bank."""

    pages: int = 0
    eligible_pages: int = 0           # evergreen, not media
    dirty_pages: int = 0              # uncommitted changes: left to their writer
    facts_open: int = 0               # open, non-event facts on eligible pages
    already_classed: int = 0
    kept_by_person: int = 0           # class_by: user (a keep, or a let-fade): never touched
    to_read: int = 0
    calls_estimated: int = 0
    input_tokens_estimated: int = 0
    output_tokens_estimated: int = 0
    engine: str | None = None         # the resolved engine's label (never a key)
    engine_reason: str | None = None
    model: str | None = None
    cost_usd_estimated: float | None = None   # at the model's list price; None when it has none
    cost_basis: str | None = None             # what the figure is, in words
    # A run:
    calls: int = 0
    answered: int = 0
    unanswered: int = 0
    classes: dict = field(default_factory=dict)
    call_failures: dict = field(default_factory=dict)
    stopped: str | None = None
    not_attempted: int = 0
    input_tokens: int = 0             # measured, when the engine reports them
    output_tokens: int = 0
    written: int = 0                  # facts written
    pages_written: int = 0
    lowered: int = 0                  # of those, charged their proven silence (confidence lowered)
    faded: int = 0                    # of those, now under the fade line (shown under "Older")
    left_for_next_run: int = 0        # facts past this run's calls (:data:`CALLS_PER_RUN`)
    changed_since_read: int = 0
    committed: bool = False
    _batches: list[Batch] = field(default_factory=list, repr=False)
    _pages: dict = field(default_factory=dict, repr=False)      # stem -> (path, text as read, subject)
    _before: dict = field(default_factory=dict, repr=False)     # rel -> bytes before this run wrote it (the undo)
    paths: list = field(default_factory=list, repr=False)       # what this run wrote, for its one commit
    _models: set = field(default_factory=set, repr=False)

    def counts(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}


def _words(predicate: str) -> str:
    return " ".join(str(predicate or "").replace("_", "-").split("-")).strip()


def _said(claim: Claim) -> str:
    return str(claim.valid_from or claim.recorded_at or "")[:10]


def _line(claim: Claim) -> str:
    said = _said(claim)
    return f"{_words(claim.predicate)}: {str(claim.object or '').strip()}" + (f" ({said})" if said else "")


def _fence_lines(body: str):
    """``(match, lines)`` of the page's claims fence when it is JSONL, else ``None`` (a legacy fence is
    `migrate_claims_jsonl`'s)."""
    match = claims._CLAIMS_BLOCK_RE.search(body or "")
    if match is None:
        return None
    payload = match.group("payload")
    if not payload.strip() or payload.strip() == "[]" or not claims.is_jsonl_payload(payload):
        return None
    return match, payload.split("\n")


def survey(memory_path, settings=None, *, limit: int | None = None, claim_ids=None) -> Survey:
    """The facts the pass would ask about. Read-only; no model call. ``limit`` caps the facts (a sample); ``claim_ids``
    keeps only those facts (a measured sample; the script has no flag for it)."""
    memory_path = Path(memory_path)
    result = Survey()
    dirty: frozenset[str] = frozenset()
    if (memory_path / ".git").exists():
        try:
            dirty = git_service.dirty_paths_sync(memory_path, "entities")
        except git_service.GitError:
            dirty = frozenset()
    subject = decay_policy.subject_lookup(memory_path)
    todo: list[tuple[str, str, str, str]] = []   # (stem, heading, claim id, text)
    for path in sorted((memory_path / "entities").glob("*.md")):
        result.pages += 1
        try:
            text = path.read_text(encoding="utf-8")
            parsed = markdown_parser.parse(path)
        except Exception:  # noqa: BLE001 — a malformed page is skipped, never fatal
            continue
        fm = dict(parsed.frontmatter or {})
        about = subject(path.stem)
        if decay_policy.resolve(fm)[0] is not decay_policy.DecayClass.evergreen or about.entity_type == "media":
            continue
        result.eligible_pages += 1
        if f"entities/{path.name}" in dirty:
            result.dirty_pages += 1
            continue
        fence = _fence_lines(parsed.body)
        if fence is None:
            continue
        heading = f"About {str(fm.get('name') or path.stem)} ({about.entity_type})"
        result._pages[path.stem] = (path, text, about)
        for raw_line in fence[1]:
            if not raw_line.strip():
                continue
            try:
                claim = Claim.from_dict(json.loads(raw_line))
            except (ValueError, TypeError):
                continue
            if not open_(claim) or is_event(claim):
                continue
            result.facts_open += 1
            if claim.class_by == "user":
                result.kept_by_person += 1
            elif claim.decay_class or claim.class_by:   # read already (a class, or the model's default)
                result.already_classed += 1
            elif claim_ids is None or claim.id in claim_ids:
                todo.append((path.stem, heading, claim.id, _line(claim)))
    if limit is not None:
        todo = todo[:max(0, limit)]
    result.to_read = len(todo)
    # Batch by page, so a call's facts share one heading.
    by_page: dict[str, list[tuple[str, str, str]]] = {}
    heads: dict[str, str] = {}
    for stem, heading, claim_id, text in todo:
        by_page.setdefault(stem, []).append((stem, claim_id, text))
        heads[stem] = heading
    for stem, rows in by_page.items():
        for start in range(0, len(rows), BATCH_FACTS):
            chunk = rows[start:start + BATCH_FACTS]
            result._batches.append(Batch([Fact(i + 1, s, cid, t) for i, (s, cid, t) in enumerate(chunk)], heads[stem]))
    result.calls_estimated = len(result._batches)
    body_chars = sum(len(b.heading) + sum(len(f.text) + 6 for f in b.facts) for b in result._batches)
    result.input_tokens_estimated = result.calls_estimated * PROMPT_TOKENS + body_chars // 4
    result.output_tokens_estimated = result.to_read * OUTPUT_TOKENS_PER_FACT
    return result


def price(result: Survey, settings) -> None:
    """Fill the model the engine would use and the estimated cost at its list price (``None`` when it has none). On a plan
    nothing is billed per call — the figure is then what the same tokens would cost at list, so the load on the plan can
    be compared; an engine with no list price shows tokens alone."""
    from api.services import agent_engine, anthropic_models, engine_select, price_supplement, pricing

    label = engine_select.engine_label(settings)
    cost = None
    try:
        if label == "claude-cli":
            result.model = anthropic_models.resolve(agent_engine.model_for_stage(settings, "fact_class")).model
            calls = max(1, result.calls_estimated)   # a long-prompt rate is per call, never on the run's total
            each = price_supplement.claude_cost(result.model, input_tokens=result.input_tokens_estimated // calls,
                                                output_tokens=result.output_tokens_estimated // calls)
            cost = None if each is None else each * calls
        elif label == "litellm":
            result.model = str(getattr(settings, "effective_consolidation_model", "") or "") or None
            cost = (pricing.estimate_cost(result.model, result.input_tokens_estimated,
                                          result.output_tokens_estimated) if result.model else None)
    except Exception:  # noqa: BLE001 — a model with no known price is no figure, not a failure
        cost = None
    result.cost_usd_estimated = None if cost is None else round(float(cost), 4)
    result.cost_basis = (None if cost is None else
                         "billed per call on the API key" if label == "litellm" else
                         "list price; a plan is not billed per call")


def messages(batch: Batch) -> list[dict]:
    lines = "\n".join(f"{f.n}. {f.text}" for f in batch.facts)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"{batch.heading}\n\n{lines}"}]


def parse(content, batch: Batch) -> dict[str, str]:
    """``claim id -> class`` for the numbers the answer covers with one of the four classes; anything else is left out."""
    raw = json_parse.parse_json_object(content)
    table = raw.get("classes") if isinstance(raw, dict) and isinstance(raw.get("classes"), dict) else raw
    if not isinstance(table, dict):
        raise ValueError("no class table")
    out: dict[str, str] = {}
    for fact in batch.facts:
        cls = decay_policy.fact_class_proposal(table.get(str(fact.n)))
        if cls is not None:
            out[fact.claim_id] = cls.value
    return out


class _Stop(Exception):
    def __init__(self, sentence: str):
        super().__init__(sentence)
        self.sentence = sentence


async def read(result: Survey, settings) -> Survey:
    """One call a batch, at most ``agent_max_concurrency`` at once, on ``settings`` as :func:`resolve_engine` resolved
    them. A batch's own failure skips it and is counted; an engine failure every later call would meet, or
    :data:`MAX_FAILURES_IN_A_ROW` in a row, stops the run — no new call starts, the answers so far are kept."""
    from api.services import agent_engine, providers

    llm_fn = providers.resolve_llm_fn(settings, model=settings.effective_consolidation_model,
                                      completion=conflict_resolver._litellm().acompletion, stage="fact_class")
    in_a_row = {"n": 0}
    stopped: list[_Stop] = []

    async def one(batch: Batch) -> None:
        if stopped:
            return
        batch.attempted = True
        try:
            response = await llm_fn(messages=messages(batch), response_format={"type": "json_object"})
            result.calls += 1
            model = getattr(response, "model", None)
            if isinstance(model, str) and model.strip():
                result._models.add(model.strip())
            usage = getattr(response, "usage", None)
            result.input_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
            result.output_tokens += int(getattr(usage, "completion_tokens", 0) or 0)
            batch.answers = parse(response.choices[0].message.content, batch)
            batch.returned = True
            in_a_row["n"] = 0
        except Exception as exc:  # noqa: BLE001 — sorted: one call's trouble, or the run's
            reason = _page_failure(exc)
            if reason is None:
                stopped.append(_Stop(f"{type(exc).__name__}: {str(exc).strip()[:300]}"))
                return
            result.call_failures[reason] = result.call_failures.get(reason, 0) + 1
            logger.warning(f"fact classes: one call skipped ({reason}: {type(exc).__name__})")
            in_a_row["n"] += 1
            if in_a_row["n"] >= MAX_FAILURES_IN_A_ROW:
                stopped.append(_Stop(f"{in_a_row['n']} calls in a row failed (last: {reason})"))

    concurrency = max(1, int(getattr(settings, "agent_max_concurrency", 1) or 1))
    import uuid

    with agent_engine.use_scope(f"fact-classes:{uuid.uuid4().hex}"):   # a plan throttle here never blocks Sleep's scope
        await conflict_resolver._overlap_pages(result._batches, one, concurrency=concurrency)
    if stopped:
        result.stopped = stopped[0].sentence
        logger.warning(f"fact classes: stopped early: {result.stopped}")
    result.not_attempted = sum(1 for b in result._batches if not b.attempted)
    for batch in result._batches:
        for cls in batch.answers.values():
            result.classes[cls] = result.classes.get(cls, 0) + 1
    result.answered = sum(len(b.answers) for b in result._batches)
    result.unanswered = sum(len(b.facts) for b in result._batches if b.returned) - result.answered
    return result


def _write_page(body: str, answers: dict[str, str | None], about, untimed, result: Survey, *,
                watermarks: dict | None = None) -> tuple[str, int]:
    """``(body, facts written)``: the fence lines whose fact is still open, classless and not the person's carry the
    answer, and are charged the silence their conversations prove at that class's pace; every other line is kept byte
    for byte."""
    from api.services import age_recompute

    fence = _fence_lines(body)
    if fence is None:
        return body, 0
    match, lines = fence
    changed = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            claim_watermarks.apply_raw(watermarks, raw)   # a date a decay pass kept off the page (`claim_watermarks`)
            claim = Claim.from_dict(raw)
        except (ValueError, TypeError, AttributeError):
            continue
        if claim.id not in answers or not isinstance(raw, dict) or not open_(claim) or is_event(claim):
            continue
        if claim.decay_class or claim.class_by:   # set since the survey (a keep, a restatement): never replaced
            continue
        cls = answers[claim.id]
        if cls:
            raw["decay_class"] = cls
        raw["class_by"] = "model"
        claim.decay_class, claim.class_by = cls, "model"
        mult = decay_policy.fact_multiplier(cls, "model", decay_policy.DecayClass.evergreen, about.entity_type)
        if age_recompute.charge_proven(raw, claim, about, mult, untimed):
            result.lowered += 1
        result.faded += claims.is_faded(Claim.from_dict(raw))
        lines[i] = claims._jsonl_line(raw)
        changed += 1
    if not changed:
        return body, 0
    return body[:match.start("payload")] + "\n".join(lines) + body[match.end("payload"):], changed


def _write_answers(memory_path: Path, result: Survey) -> list[str]:
    """Write every answer onto its page (a page written since the survey is left to its writer) and return the paths to
    commit, ledgers included; what each held before is kept for :func:`restore`. No lock, no commit: the caller holds
    the bank (Sleep's window, or :func:`apply`'s admission)."""
    from api.services import episode_time

    answers: dict[str, dict[str, str | None]] = {}
    for batch in result._batches:
        if not batch.returned:
            continue   # a failed or stopped call: its facts wait for the next run
        for fact in batch.facts:
            # No class in the answer: read, like Stage 1's, the default (``class_by: model``), never asked again.
            answers.setdefault(fact.page, {})[fact.claim_id] = batch.answers.get(fact.claim_id)
    untimed = episode_time.untimed_ids(memory_path)
    watermarks = claim_watermarks.load(memory_path)
    rels: list[str] = []
    for stem, page_answers in answers.items():
        path, surveyed, about = result._pages[stem]
        if path.read_text(encoding="utf-8") != surveyed:   # written since the survey: its writer's to commit
            result.changed_since_read += len(page_answers)
            continue
        parsed = markdown_parser.parse(path)
        body, n = _write_page(parsed.body, page_answers, about, untimed, result, watermarks=watermarks)
        if not n:
            continue
        for rel in claims_ledger.with_ledgers(memory_path, [f"entities/{path.name}"], existing_only=False):
            target = memory_path / rel
            result._before.setdefault(rel, target.read_bytes() if target.exists() else None)
        markdown_parser.write(path, dict(parsed.frontmatter or {}), body)
        rels.append(f"entities/{path.name}")
        result.written += n
    result.pages_written = len(rels)
    result.paths = claims_ledger.with_ledgers(memory_path, rels, existing_only=True)
    return result.paths


def restore(memory_path: Path, result: Survey) -> None:
    """Undo a run whose commit failed: every file it wrote goes back to what it held, unstaged. Never raises."""
    memory_path = Path(memory_path)
    for rel, data in result._before.items():
        path = memory_path / rel
        try:
            if data is None:
                path.unlink(missing_ok=True)
            else:
                tmp = path.with_name(path.name + ".restore.tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
        except OSError as exc:
            logger.warning(f"fact classes: a file was not put back ({type(exc).__name__})")
    if result._before and (memory_path / ".git").exists():
        try:
            git_service.run_git_write_sync(memory_path, "reset", "-q", "--", *sorted(result._before))
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"fact classes: unstage failed ({type(exc).__name__})")


def commit_message(result: Survey, *, trigger: str) -> str:
    return git_service.build_commit_message(
        f"Fact classes read: {result.written} fact(s) on {result.pages_written} page(s)",
        [f"{rel}: updated (fact classes, trigger: {trigger})" for rel in result.paths],
        authors=sorted(result._models) or ["cicada"], engine=result.engine)


def apply(memory_path, result: Survey, *, sleep_running: Callable[[], bool], settings=None,
          engine: str | None = None) -> Survey:
    """The script's write: every answer in ONE commit authored by the model that answered. Raises
    :class:`SleepRunning` before writing anything when Sleep holds the pages or a run is in progress."""
    memory_path = Path(memory_path)
    if engine is not None:
        result.engine = engine
    with write_admission.admitted(memory_path, refuse=lambda: SleepRunning("Sleep is holding this bank's pages")):
        if sleep_running():
            raise SleepRunning("a Sleep run is in progress; read the classes after it ends")
        with page_lock.page_lock(memory_path):
            _write_answers(memory_path, result)
            if result.paths and (memory_path / ".git").exists():
                try:
                    git_service.commit_paths_sync(memory_path, commit_message(result, trigger=TRIGGER), result.paths)
                except Exception:
                    restore(memory_path, result)
                    raise
                result.committed = True
    if result.written:
        logger.info(f"fact classes: {result.written} fact(s) on {result.pages_written} page(s), {result.faded} faded")
    return result


async def engine_for(settings, *, user_triggered: bool, allow_metered: bool = False) -> tuple[object | None, str, str]:
    """``(resolved settings, engine label, why)``; settings ``None`` when nothing may read here. Sleep's engine when it is
    a plan (ruling 4b's switch on a scheduled run) or a local model; else the person's Claude plan beside it; a metered
    key only when ``allow_metered`` (the script, by name). Nothing is sent."""
    from api.services import engine_select, web_lookup

    resolved, _why = await engine_select.resolve_settings(settings, user_triggered=user_triggered)
    label = engine_select.engine_label(resolved)
    mode = str(getattr(resolved, "llm_mode", "") or "").strip().lower()
    registry = web_lookup._registry(settings)
    has_engine = not engine_select.no_engine(resolved)
    if has_engine and mode in engine_select.CLI_MODES:
        if mode in engine_select.SUBSCRIPTION_MODES and not user_triggered \
                and not engine_select.scheduled_plan_allowed(registry):
            return None, label, "scheduled_plan"
        return resolved, label, "plan"
    if has_engine and mode == "local":
        return resolved, label, "local"
    beside, why = await engine_select.claude_plan_beside(settings, registry, user_triggered=user_triggered)
    if beside is not None:
        return beside, engine_select.engine_label(beside), "plan"
    if has_engine and mode == "byok":
        return (resolved, label, "metered") if allow_metered else (None, label, "metered_only")
    return None, label, why if has_engine else "no_engine"


async def run_tail(memory_path, settings, *, user_triggered: bool, engine=None) -> Survey:
    """Sleep's step: survey, at most :data:`CALLS_PER_RUN` calls, then the answers written (no commit: the caller commits
    ``result.paths`` as one commit, and calls :func:`restore` if that fails). No unread fact: no engine is resolved and
    nothing is sent. A failure while writing puts every page back and raises."""
    memory_path = Path(memory_path)
    result = await asyncio.to_thread(survey, memory_path, settings)
    if len(result._batches) > CALLS_PER_RUN:
        result.left_for_next_run = sum(len(b.facts) for b in result._batches[CALLS_PER_RUN:])
        del result._batches[CALLS_PER_RUN:]
    if not result._batches:
        return result
    resolved, result.engine, result.engine_reason = (
        engine if engine is not None else await engine_for(settings, user_triggered=user_triggered))
    if resolved is None:
        return result
    await read(result, resolved)
    if result.answered:
        try:
            await asyncio.to_thread(_write_answers, memory_path, result)
        except Exception:
            await asyncio.to_thread(restore, memory_path, result)
            raise
    return result


def run(memory_path, settings, *, mode: str, sleep_running: Callable[[], bool] = lambda: True,
        limit: int | None = None, claim_ids=None, allow_metered: bool = False,
        backend_problem: Callable[[], str | None] = lambda: None) -> Survey:
    """The script. ``mode``: ``"dry"`` (the report: counts, the engine and the estimate, no call) or ``"apply"`` (the
    calls, then one commit). The engine is :func:`engine_for`'s, as a person-started run; ``apply`` raises
    :class:`EngineRefused` before any call when nothing may read (a metered key unless ``allow_metered``)."""
    result = survey(memory_path, settings, limit=limit, claim_ids=claim_ids)
    resolved, result.engine, result.engine_reason = asyncio.run(
        engine_for(settings, user_triggered=True, allow_metered=allow_metered))
    price(result, resolved or settings)
    if mode == "dry" or not result._batches:
        return result
    if resolved is None:
        raise EngineRefused(f"no engine may read the classes here ({result.engine_reason}): sign in to a plan, or pass "
                            "--allow-metered to spend the API key", engine=result.engine)
    if sleep_running():
        problem = backend_problem()
        raise SleepRunning(f"{problem}; nothing was written; run again once it answers" if problem
                           else "a Sleep run is in progress; read the classes after it ends")   # before spending a call
    asyncio.run(read(result, resolved))
    if result.answered:
        apply(memory_path, result, sleep_running=sleep_running, settings=resolved)
    return result


def dumps(result: Survey) -> str:
    return json.dumps(result.counts(), sort_keys=True)
