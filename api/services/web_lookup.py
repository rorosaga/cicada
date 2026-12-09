"""The web lookup on Sleep's tail: who searches, on which engine, under which gate (owner ruling 2026-10-16, G61).

The owner, 2026-10-16: "Runs from your Claude plan in runs you start; a scheduled metered run costs a few cents more."

After the last batch's nudges, a bounded step looks up public-thing questions (``web_settle.classify``) and settles
the ones the search answers. The rules, each enforced here:

* **The gate.** ``CICADA_ALLOW_CONNECTOR_FETCH`` governs it: a lookup Sleep starts on its own is an unattended fetch.
* **Ruling 4.** A run the person started may use their Claude plan: one ``claude -p`` per question whose ONE tool is
  the plan's web search (``agent_engine.CallPolicy.web_search``). A scheduled run never uses a plan — not even an
  explicit ``CICADA_LLM_MODE`` pin. On a metered engine (an API key) either run may use that provider's own search
  (litellm's ``web_search_options``) at its price, recorded as an ``llm_call`` of stage ``web_check`` tagged with the
  run, so Past reads shows it with its basis (ruling 12) — but only a provider whose searches litellm REPORTS
  (:data:`SEARCH_REPORTED_PROVIDERS`: Anthropic's ``server_tool_use`` blocks come back as tool calls with their query).
  Any other metered engine (OpenRouter, OpenAI's search models, Gemini, xAI…) skips the step with
  ``search_unreported`` before any paid call: its searches could never pass the pinned-query check, so every lookup
  would be paid for and thrown away. The ChatGPT plan and a local model get no search: skipped.
* **Nothing dangles.** Every file a settle touches is snapshotted first; when the run's commit fails, :func:`restore`
  puts them back and unstages them, so a later ``git add -A`` never commits a settle under the wrong author.
* **What leaves the machine.** The search query is ``web_settle.query_for`` — the subject's name and at most one
  generic category word (none when unsure; none on a question about what the thing IS) — pinned in the prompt, and
  every search the engine reports is held to it: a call that searched anything else (or nothing) is discarded,
  nothing is settled from it. Unchanged by the context below: what reaches the search provider is the pinned query.
* **The local context (owner ruling 2026-10-16, amends ruling 27: "Yes, use local context").** The prompt — to the
  same engine that read those conversations during Sleep — also carries what Cicada already knows about the subject
  (``web_settle.local_context``: its one-line description and up to two lines where it was mentioned, ≤ 600
  characters, scrubbed, people's names and paths out), so the model can tell WHICH result is the thing the person
  meant: a name can be a restaurant, a town and a product at once. It is never searched for. The option labels ride
  too; a label naming a person, or saying "my"/"her", keeps the question home (``web_settle.classify``).
* **Order.** Clarifications ("what is X") first; then conflicts, those with a mention line before those without — a
  "which of two different things" conflict is answerable only through the context, otherwise the model is unsure.
* **What a thing is** (owner, 2026-10-16). A type or description conflict (``is-a`` included, though multi-valued)
  settles on one option only when the answer says the page rules the others out — it defines the subject as that
  option and nowhere as another — and on the item's own "both" option when the page describes it as more than one of
  them (owner 2026-10-19: "Is <a public tool> an AI agent or an AI code editor?" is a search's to answer, not the
  inbox's); never on an option the item does not have.
* **Caps.** ``web_check_per_run`` questions a run (default 8), at most two searches a call; a question already looked
  up and left open is not looked up again for 30 days (a memo outside every bank, ids and enums only).
* **The settling step (rulings 54, 54a, ``settling_agent``).** Inside the same caps: a public handle against a named
  person, and any conflict whose page tracks a source Cicada may open, go to that step first. It runs on the Claude plan
  only (:func:`_plan_only`); a public thing's pinned search below comes only when no source answered.
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from loguru import logger

from api.services import entity_relations, web_settle

STAGE = "web_check"
DEFAULT_PER_RUN = 8
#: Metered providers whose web searches litellm reports with their query (``tool_calls`` named ``web_search``), so the
#: pinned-query check can pass. Keyed by ``byok.provider_for_model`` — the router is who answers, so
#: ``openrouter/anthropic/…`` is OpenRouter (its web plugin reports no query) and skips.
SEARCH_REPORTED_PROVIDERS = frozenset({"anthropic"})
MAX_SEARCHES = 2
RETRY_DAYS = 30
TIMEOUT_S = 120.0

#: The sure bar (2026-10-19, measured): a small model answered "not sure" on 6 of 10 things its own search named
#: outright, where a larger one settled 10 of 10. It was asked for "that page's own words, verbatim" — but a search
#: tool shows result text, not the page, so a literal model could never meet that bar. The quote is now the result
#: text it was shown, and the prompt says what IS sure (one public thing the results name) as plainly as what is not
#: (different things sharing the name — a small local place, typically — with notes that do not say which).
SYSTEM_PROMPT = (
    "You look up ONE public thing on the web to answer one question about it. Use the web search tool with exactly "
    "the query you are given, word for word, at most twice; never add, remove or change a word, and never search for "
    "anything else. You may also be given the person's own notes about the subject. They are only for telling which "
    "result is about the thing the person meant (one name can belong to a restaurant, a town and a product at once): "
    "never search for their words, and never answer from them; a description in them is a guess and may be wrong. "
    "Answer from what the search results say.\n"
    "Answer {\"sure\": true} when the results clearly describe one public thing by this name and nothing in the notes "
    "points to a different thing: a paper, book, film, series, song, quote, method, standard, product, event or "
    "organisation that the results name outright is a sure answer, even when the notes say little.\n"
    "Answer {\"sure\": false} when the results are about different things that share the name and the notes do not "
    "say which one the person meant (usual for a small local place (a restaurant, a shop, a clinic) searched by its "
    "name alone), when the results do not answer the question, or when the subject could be a private person or "
    "someone's own file or project.\n"
    "Reply with one JSON object and nothing else: {\"sure\": true, \"option_key\": <the key of the option that is "
    "true, for a choice>, \"answer\": <one short phrase, at most 25 words, for a 'what is it' question>, \"url\": "
    "<the link of the result that says it>, \"quote\": <the words of that result that say it, as the search showed "
    "them to you, at most 240 characters>}."
)


#: A question about what the thing IS (``web_settle.TYPE_PREDICATES``; owner, 2026-10-16): one option settles only when
#: the page rules the others out; the item's own "both" option when the page says it is all of them at once.
TYPE_RULES = (
    "Rules for this question: judge the options only against a page about the one subject the notes point to, and cite "
    "it. When that page defines the subject as one option and describes it nowhere as any other, choose that option "
    "and add \"others_ruled_out\": true. When the page describes the subject as more than one of the options (an editor "
    "with a built-in agent, a company that also makes hardware), choose option_key {both!r}; with no such option, "
    "answer {{\"sure\": false}}. When the name belongs to different things and the notes do not say which one the "
    "person meant, answer {{\"sure\": false}}. Never answer with an option that is not listed."
)


@dataclass
class Answer:
    item_id: str
    ok: bool
    reason: str = ""
    option_key: str | None = None
    answer: str | None = None
    url: str = ""
    quote: str = ""
    #: A pair's answer (2026-10-29): how the two are related (`entity_relations`), or ``different``.
    relation: str | None = None
    #: Ruling 54: the settling step's confidence, its model, and the links it proposes (never opened until taken).
    confidence: float | None = None
    model: str | None = None
    proposals: list = field(default_factory=list)
    #: Ruling 54a: the page's own tracked source answered it (``web_settle.settle(via_source=True)``).
    via_source: bool = False


@dataclass
class Report:
    looked_up: int = 0
    settled: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    paths: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    engine: str | None = None
    models: list[str] = field(default_factory=list)
    reason: str | None = None   # why the whole step did nothing (an enum), when it did nothing
    #: What each touched path held before the first settle wrote it (``None``: it did not exist) — for :func:`restore`.
    before: dict[str, bytes | None] = field(default_factory=dict)
    settled_items: list[str] = field(default_factory=list)
    #: The settling step's counts: one row per question (numbers only, ``settling_agent.Ledger``), and what the questions
    #: considered held (``settling_agent.tracked_public``'s kinds, plus ``none``).
    questions: list[dict] = field(default_factory=list)
    source_kinds: dict[str, int] = field(default_factory=dict)

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def totals(self) -> dict[str, float]:
        """The step's counts over the run, for the log: never a query, a link or a name."""
        out: dict[str, float] = {}
        for row in self.questions:
            for key, value in row.items():
                out[key] = round(out.get(key, 0) + value, 1)
        return out


#: A "same as?" question about two public things (2026-10-29): each name searched alone, the relation answered.
PAIR_SYSTEM_PROMPT = (
    "You look up TWO public things on the web to tell how they are related. Use the web search tool with only the "
    "queries you are given, word for word, one search each; never add, remove or change a word, and never search for "
    "anything else. You may also be given the person's own notes about them: they are only for telling which result "
    "is about the thing the person meant, never something to search for or to answer from.\n"
    "Answer from what the search results say. Call the first thing B and the second A.\n"
    "Answer {\"sure\": true, \"relation\": \"same\"} only when the results say B is simply another name for A.\n"
    "Otherwise answer {\"sure\": true} with the relation of B to A:\n" + entity_relations.PROMPT_LINES +
    "- \"different\": two different things with none of these relations.\n"
    "Answer {\"sure\": false} when the results do not say, when a name belongs to several different things and the "
    "notes do not say which, or when either could be a private person or someone's own file or project.\n"
    "Reply with one JSON object and nothing else: {\"sure\": true, \"relation\": <one of the words above>, \"url\": "
    "<the link of the result that says it>, \"quote\": <the words of that result that say it, as the search showed "
    "them to you, at most 240 characters>}."
)


def build_messages(c: web_settle.Candidate, context: list[str] | None = None) -> list[dict]:
    if c.kind == web_settle.PAIR:
        lines = [f"B: {c.name}", f"A: {c.other_name}",
                 "Search queries (use exactly these, one search each): " + " | ".join(web_settle.queries_for(c))]
        if context:
            lines.append("The person's own notes about B (only for telling which result is the one they meant; never "
                         "search for these words):")
            lines += [f"  {line}" for line in context]
        lines.append(f"Question: is {c.name} the same thing as {c.other_name}? If not, how is {c.name} related to "
                     f"{c.other_name}?")
        return [{"role": "system", "content": PAIR_SYSTEM_PROMPT}, {"role": "user", "content": "\n".join(lines)}]
    query = web_settle.query_for(c)
    lines = [f"Subject: {c.name}", f"Search query (use exactly this): {query}"]
    if context:
        lines.append("The person's own notes about this subject (only for telling which result is the one they "
                     "meant; never search for these words):")
        lines += [f"  {line}" for line in context]
    if c.kind == "conflict":
        lines.append(f"Question: which of these is true of {c.name}?")
        lines += [f"  option_key {key!r}: {label}" for key, label in c.options]
        if c.type_question:
            if c.both_key:
                lines.append(f"  option_key {c.both_key!r}: all of the above are true of this one {c.name}")
            lines.append(TYPE_RULES.format(both=c.both_key or "(none)"))
    else:
        lines.append(f"Question: what is {c.name}? Answer in one short phrase.")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "\n".join(lines)}]


def _content(resp: Any) -> str:
    try:
        return str(resp["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        try:
            return str(resp.choices[0].message.content or "")
        except Exception:  # noqa: BLE001
            return ""


def searched_queries(resp: Any) -> list[str]:
    """Every search the call made, as its query: the plan's stream (``tool_uses``) or a metered response's tool calls."""
    out: list[str] = []
    # A litellm ModelResponse raises AttributeError on a missing key: read a dict as a dict, anything else by attribute.
    uses = resp.get("tool_uses") if isinstance(resp, dict) else getattr(resp, "tool_uses", None)
    for row in uses or []:
        if isinstance(row, (list, tuple)) and len(row) == 2 and "search" in str(row[0]).lower():
            out.append(str((row[1] or {}).get("query") or ""))
    if uses is None:
        try:
            calls = resp.choices[0].message.tool_calls or []
        except Exception:  # noqa: BLE001
            try:
                calls = resp["choices"][0]["message"].get("tool_calls") or []
            except Exception:  # noqa: BLE001
                calls = []
        for call in calls:
            fn = call.get("function") if isinstance(call, dict) else getattr(call, "function", None)
            name = (fn.get("name") if isinstance(fn, dict) else getattr(fn, "name", "")) or ""
            if "search" not in str(name).lower():
                continue
            raw = (fn.get("arguments") if isinstance(fn, dict) else getattr(fn, "arguments", "")) or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (ValueError, TypeError):
                args = {}
            out.append(str(args.get("query") or ""))
    return out


def _norm(q: str) -> str:
    return " ".join(re.sub(r"[\"'`]", "", q or "").split()).lower()


def queries_ok(queries: list[str], pinned: str | tuple[str, ...]) -> bool:
    """At least one search, at most :data:`MAX_SEARCHES`, every one a pinned query word for word (case and quotes
    aside). An answer from no search is no lookup; a search for anything else may have carried something else.
    ``pinned``: the one query, or a pair's two (`web_settle.queries_for`)."""
    allowed = {_norm(q) for q in ((pinned,) if isinstance(pinned, str) else pinned)}
    return 0 < len(queries) <= MAX_SEARCHES and all(_norm(q) in allowed for q in queries)


def parse_answer(c: web_settle.Candidate, text: str) -> Answer:
    from api.services.json_parse import parse_json_object

    try:
        data = parse_json_object(text)
    except Exception:  # noqa: BLE001
        data = None
    if not isinstance(data, dict):
        return Answer(c.item_id, False, "unreadable")
    if data.get("sure") is not True:
        return Answer(c.item_id, False, "unsure")
    url, quote = str(data.get("url") or "").strip(), str(data.get("quote") or "").strip()
    if not url or not quote:
        return Answer(c.item_id, False, "no_citation")
    if c.kind == web_settle.PAIR:
        relation = entity_relations.clean(data.get("relation"))
        if relation == "same":
            return Answer(c.item_id, False, "same")   # never a merge by a check: the person's tap merges
        if relation not in entity_relations.RELATIONS and relation != entity_relations.DIFFERENT:
            return Answer(c.item_id, False, "no_relation")
        if relation in entity_relations.RELATIONS and not entity_relations.plausible(relation, c.name, c.other_name):
            return Answer(c.item_id, False, "reversed")   # the direction guard: one name carries the other's
        return Answer(c.item_id, True, url=url, quote=quote, relation=relation)
    if c.kind == "conflict":
        key = str(data.get("option_key") or "").strip()
        if c.different_things and not web_settle.names_the_subject(dict(c.options).get(key, ""), c.subject_names):
            # Two things sharing a name: only the page's own name settles, never "both" (2026-10-20).
            return Answer(c.item_id, False, "different_thing")
        if c.both_key and key == c.both_key:
            return Answer(c.item_id, True, option_key=key, url=url, quote=quote)
        if key not in {k for k, _ in c.options}:
            return Answer(c.item_id, False, "no_option")
        if c.type_question and data.get("others_ruled_out") is not True:
            # What a thing is may be several things: one option settles only on a page that rules the others out.
            return Answer(c.item_id, False, "not_exclusive")
        return Answer(c.item_id, True, option_key=key, url=url, quote=quote)
    answer = " ".join(str(data.get("answer") or "").split())
    if not answer:
        return Answer(c.item_id, False, "no_answer")
    return Answer(c.item_id, True, answer=answer, url=url, quote=quote)


# --------------------------------------------------------------------------- the memo (outside every bank)


def _memo_path(memory_path: Path) -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "web_check" / f"{Path(memory_path).name}.json"


def load_memo(memory_path: Path) -> dict[str, dict]:
    try:
        raw = json.loads(_memo_path(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_memo(memory_path: Path, memo: dict[str, dict]) -> None:
    path = _memo_path(memory_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(memo, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        logger.debug(f"web check memo not saved: {type(exc).__name__}")


def _recent(memo: dict[str, dict], item_id: str, today: date) -> bool:
    at = str((memo.get(item_id) or {}).get("at") or "")
    return bool(at) and at >= (today - timedelta(days=RETRY_DAYS)).isoformat()


# --------------------------------------------------------------------------- the engine


def _registry(settings):
    try:
        from api.services.connections.registry import get_registry

        return get_registry(settings)
    except Exception:  # noqa: BLE001 — no registry reads as the switch off
        return None


async def engine_for(settings, *, user_triggered: bool) -> tuple[Any, str | None, str]:
    """``(resolved settings, engine label, reason)``; settings ``None`` when no engine may search here."""
    from api.services import engine_select

    resolved, _why = await engine_select.resolve_settings(settings, user_triggered=user_triggered)
    mode = str(getattr(resolved, "llm_mode", "byok") or "byok").strip().lower()
    label = engine_select.engine_label(resolved)
    if engine_select.no_engine(resolved):
        return None, label, "no_engine"
    if mode in engine_select.SUBSCRIPTION_MODES:
        # Ruling 4 — even under an explicit env pin; ruling 4b — unless the person let scheduled runs use the plan.
        if not user_triggered and not engine_select.scheduled_plan_allowed(_registry(settings)):
            return None, label, "scheduled_plan"
        if mode != "agent":
            return None, label, "no_search_tool"
        return lookup_tier(resolved, settings), label, "plan"
    if mode != "byok":
        return None, label, "no_search_tool"
    from api.services import engine_roles

    # The model the call is sent on: the Researcher's own when the person chose one (ruling 85), else the main one.
    model = engine_roles.model_for(resolved, STAGE) or str(getattr(resolved, "litellm_model", "") or "")
    from api.services.connections import byok

    if byok.provider_for_model(model) not in SEARCH_REPORTED_PROVIDERS:
        return None, label, "search_unreported"   # decided before any paid call
    try:
        from api.services.price_supplement import load_litellm
        litellm = load_litellm()

        can = bool(litellm.supports_web_search(model=model))
    except Exception:  # noqa: BLE001 — an unknown model has no known search
        can = False
    return (resolved, label, "metered") if can else (None, label, "no_search_tool")


def lookup_tier(resolved, settings):
    """The plan model a lookup runs on: ``web_check_agent_model`` for this one call (2026-10-19, measured: a cheap
    Sleep tier said "not sure" on things its own search named outright), else the person's own. Same plan, same
    scheduled-plan switch and limits — only the tier changes; a metered key is never touched (its model is the
    person's spend to choose). The ledger records the model that answered (``agent_engine.model_from_envelope``)."""
    tier = str(getattr(settings, "web_check_agent_model", "") or "").strip()
    if not tier or not hasattr(resolved, "model_copy"):
        return resolved
    return resolved.model_copy(update={"agent_model": tier})


def default_llm_fn(resolved, *, sink: Callable[..., None] | None = None) -> Callable[..., Any]:
    """The engine call; ``sink`` replaces the usage ledger (the dry run passes a no-op: it writes nothing)."""
    from api.services import providers

    if str(getattr(resolved, "llm_mode", "")).lower() == "agent":
        return providers.resolve_llm_fn(resolved, stage=STAGE, is_async=False, sink=sink)
    from api.services.price_supplement import load_litellm
    litellm = load_litellm()

    return providers.resolve_llm_fn(resolved, stage=STAGE, completion=litellm.completion, sink=sink)


def _model_of(resp: Any) -> str | None:
    try:
        return str(resp["model"] or "") or None
    except (KeyError, TypeError):
        return str(getattr(resp, "model", "") or "") or None


def _snapshot(memory_path: Path, report: Report, rels: list[str]) -> None:
    for rel in rels:
        if rel in report.before:
            continue   # the first snapshot is the state before this run
        path = memory_path / rel
        try:
            report.before[rel] = path.read_bytes() if path.is_file() else None
        except OSError:
            report.before[rel] = None


def restore(memory_path: Path, report: Report) -> None:
    """Undo this run's settles after a failed commit: every touched file goes back to what it held (a new one is
    removed), the paths are unstaged, and the memo forgets them so the next run may look again. Never raises."""
    from api.services import bank_index, git_service

    memory_path = Path(memory_path)
    for rel, data in report.before.items():
        path = memory_path / rel
        try:
            if data is None:
                path.unlink(missing_ok=True)
            else:
                tmp = path.with_name(path.name + ".restore.tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
        except OSError as exc:
            logger.warning(f"web check restore: a file was not put back ({type(exc).__name__})")
    if report.before and (memory_path / ".git").exists():
        try:   # a failed commit may have staged them: the index goes back to HEAD for these paths only
            git_service.run_git_write_sync(memory_path, "reset", "-q", "--", *sorted(report.before))
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"web check restore: unstage failed ({type(exc).__name__})")
    bank_index.invalidate(memory_path)
    if report.settled_items:
        memo = load_memo(memory_path)
        for item_id in report.settled_items:
            memo.pop(item_id, None)
        save_memo(memory_path, memo)


def _order(item: tuple[web_settle.Candidate, list[str]]) -> tuple[int, int]:
    """Clarifications first; then conflicts with a line where the subject was mentioned, then those without (a
    "which of two different things did you mean" conflict is answerable only through that line)."""
    c, context = item
    rank = web_settle.KIND_ORDER.get(c.kind, 2)
    return (rank, 0 if c.kind != "conflict" or web_settle.has_mentions(context) else 1)


def select(memory_path: Path, facts: web_settle.BankFacts, memo: dict[str, dict], today: date, *, cap: int,
           skip: frozenset[str] = frozenset(), include_recent: bool = False,
           ) -> tuple[list[tuple[web_settle.Candidate, list[str]]], int]:
    """``(the next ``cap`` questions with their local context, how many were eligible)`` — read-only, engine-free.
    A question looked up in the last 30 days waits (unless ``include_recent``: the dry run's re-measure); a page or item
    with someone's uncommitted edit is not ours to commit (the G85 smear) and waits."""
    from api.services import inbox_context, pending_store

    def _dirty(c: web_settle.Candidate) -> bool:
        return bool(skip & {f"entities/{c.entity_id}.md", f"inbox/{c.item_id}.md", pending_store.PENDING_STORE_FILE,
                            *([f"entities/{c.other_id}.md"] if c.other_id else [])})

    wanted = web_settle.candidates(memory_path, facts=facts)
    wanted += source_items(memory_path, facts, already={c.item_id for c in wanted})
    eligible = [c for c in wanted if (include_recent or not _recent(memo, c.item_id, today)) and not _dirty(c)]
    if not eligible:
        return [], 0
    ctx = inbox_context.InboxContext(Path(memory_path), today=today.isoformat())
    picked: list[tuple[web_settle.Candidate, list[str]]] = []
    for c in eligible:
        context = web_settle.local_context(memory_path, c, facts, ctx=ctx)
        if not c.category:
            # The description named no category: one word from where it was mentioned ("the restaurant <name>").
            c.category = web_settle.context_category(c, context)
            c.category_from = "context" if c.category else ""
        picked.append((c, context))
    picked.sort(key=_order)   # stable: the served order (`question_order`) within each rank
    return _capped(picked, cap), len(eligible)


def _capped(picked: list[tuple[web_settle.Candidate, list[str]]], cap: int) -> list[tuple[web_settle.Candidate, list[str]]]:
    """The run's questions: a settling step's question is many calls, so those have their own smaller caps
    (``settling_agent.HANDLES_PER_DRAIN``, ``QUESTIONS_PER_DRAIN``) inside the run's own."""
    from api.services import settling_agent

    out: list[tuple[web_settle.Candidate, list[str]]] = []
    handles = worked = 0
    for c, context in picked:
        if len(out) >= cap:
            break
        if c.handle is not None or c.scope == "source":
            if c.handle is not None:
                if handles >= settling_agent.HANDLES_PER_DRAIN:
                    continue
                handles += 1
            if worked >= settling_agent.QUESTIONS_PER_DRAIN:
                continue
            worked += 1
        out.append((c, context))
    return out


def source_items(memory_path: Path, facts: web_settle.BankFacts, *, already: set[str],
                 kinds: dict[str, int] | None = None) -> list[web_settle.Candidate]:
    """Ruling 54a: an open conflict no search may touch (a private person, a private predicate) that the page's own
    tracked sources may answer. A proposed, walled or missing source answers nothing here: the question stays, and a
    walled tracked source is already on ruling 26's list for the person's agent. ``kinds`` counts what each conflict
    held (``open``, ``walled``, ``on_ask``, ``proposed``, ``none``)."""
    from api.services import inbox_service, markdown_parser, predicates, settling_agent

    memory_path = Path(memory_path)
    out: list[tuple[int, web_settle.Candidate]] = []
    # The order the inbox serves (ruling 70): the drain's cap keeps the first few, so never file order.
    served = {i.id: n for n, i in enumerate(inbox_service.load_inbox(memory_path))}
    for path in sorted((memory_path / "inbox").glob("inbox-*.md")):
        if path.stem not in served:
            continue
        try:
            fm = markdown_parser.parse(path).frontmatter
        except Exception:  # noqa: BLE001 — a question that cannot be read waits
            continue
        entity_id = str(fm.get("entity_id") or "")
        page = facts.pages.get(entity_id)
        if fm.get("kind") != "conflict" or page is None or fm.get(web_settle.UNDONE_KEY) == "undone":
            continue
        if entity_id == facts.owner_id or page.get("owner") is True:
            continue
        predicate = str(fm.get("predicate") or "")
        # Ruling 26: only a predicate the vocabulary KNOWS is single-valued closes an older value.
        if predicates.cardinality(memory_path, predicate) != "single":
            continue
        tracked, held = settling_agent.tracked_public(memory_path, (entity_id,))
        if kinds is not None:
            key = ("open" if tracked else "walled" if held["walled"] else "on_ask" if held["on_ask"]
                   else "proposed" if held["proposed"] else "none")
            kinds[key] = kinds.get(key, 0) + 1
        if not tracked or path.stem in already:
            continue
        c = web_settle.candidate(memory_path, path, facts, via_source=True)
        if c is not None and len(c.options) >= 2:
            out.append((served[path.stem], c))
    out.sort(key=lambda t: t[0])
    return [c for _n, c in out]


async def _handle_answer(fn, memory_path: Path, c: web_settle.Candidate, facts, report: Report, fetch=None) -> Answer:
    """Ruling 54: the settling step's answer: the model's judgement, its citation checked on what was opened."""
    from api.services import name_guard, public_handle, settling_agent

    guard = None
    if c.handle.searchable:
        try:
            guard = await asyncio.to_thread(name_guard.guard_for, memory_path, facts or web_settle.bank_facts(memory_path))
        except name_guard.GuardUnreadable:
            guard = None   # fail closed: what leaves stops, the tracked sources may still answer
    if guard is None and not settling_agent.tracked_public(memory_path, (c.handle.named_id, c.handle.handle_id))[0]:
        return Answer(c.item_id, False, "guard_unreadable")
    result = await settling_agent.handle_question(fn, memory_path, c.handle, guard=guard, fetch=fetch)
    report.questions.append(result.run.ledger.as_dict())
    if result.run.model and result.run.model not in report.models:
        report.models.append(result.run.model)
    if result.data is None:
        return Answer(c.item_id, False, result.reason or "unsure", model=result.run.model)
    proposals = result.data.get("propose") if isinstance(result.data.get("propose"), list) else []
    if result.data.get("sure") is not True:
        return Answer(c.item_id, False, "unsure", model=result.run.model, proposals=proposals)
    citation = public_handle.cited(result.data, result.run.pages)
    if not citation.ok:
        return Answer(c.item_id, False, citation.reason, model=result.run.model, proposals=proposals)
    return Answer(c.item_id, True, url=citation.ref, quote=citation.quote, relation="same", confidence=citation.confidence,
                  model=result.run.model, proposals=proposals)


async def _source_answer(fn, memory_path: Path, c: web_settle.Candidate, report: Report, fetch=None) -> Answer:
    """Ruling 54a: one conflict from the page's own tracked sources, the quote checked on the page opened."""
    from api.services import settling_agent

    result = await settling_agent.source_question(fn, memory_path, c, fetch=fetch)
    report.questions.append(result.run.ledger.as_dict())
    if result.run.model and result.run.model not in report.models:
        report.models.append(result.run.model)
    if result.data is None:
        return Answer(c.item_id, False, result.reason or "unsure", model=result.run.model)
    proposals = result.data.get("propose") if isinstance(result.data.get("propose"), list) else []
    if result.data.get("sure") is not True:
        return Answer(c.item_id, False, "unsure", model=result.run.model, proposals=proposals)
    url, quote = str(result.data.get("url") or "").strip(), str(result.data.get("quote") or "").strip()
    key = str(result.data.get("option_key") or "").strip()
    label = dict(c.options).get(key)
    page = result.run.pages.get(url)
    if label is None:
        return Answer(c.item_id, False, "no_option", model=result.run.model, proposals=proposals)
    quote = settling_agent.located_quote(page, quote) if page is not None else None
    if quote is None:
        return Answer(c.item_id, False, "quote_not_on_page", model=result.run.model, proposals=proposals)
    return Answer(c.item_id, True, option_key=key, url=url, quote=quote, via_source=True, model=result.run.model,
                  proposals=proposals)


async def look_up(fn: Callable[..., Any], todo: list[tuple[web_settle.Candidate, list[str]]], report: Report,
                  raw_sink: Callable[[web_settle.Candidate, Any], None] | None = None, *,
                  memory_path: Path | None = None, facts: web_settle.BankFacts | None = None, fetch=None,
                  settling: bool = False) -> list[tuple[web_settle.Candidate, Answer]]:
    """One engine call per question; an answer counts only when every search was the pinned query. Writes nothing.
    ``raw_sink`` (the dry-run script's ``--trace-raw``, for the person's own eyes) is handed each raw response.
    ``settling``: this engine is the Claude plan (``engine_for``'s ``plan``), the one place the settling step is allowed.
    Then a public handle goes to that step, and any conflict whose page tracks a source reads that first (54a). Without
    it, a handle or a source-only question is not worked, and a public conflict goes straight to its pinned search."""
    from api.services import settling_agent

    answers: list[tuple[web_settle.Candidate, Answer]] = []
    for c, context in todo:
        report.looked_up += 1
        try:
            if c.handle is not None or c.scope == "source":
                if not settling or memory_path is None:
                    answers.append((c, Answer(c.item_id, False, "metered_only")))
                    continue
            if c.handle is not None:
                answers.append((c, await _handle_answer(fn, Path(memory_path), c, facts, report, fetch=fetch)))
                continue
            if settling and memory_path is not None and c.kind == "conflict" \
                    and c.entity_id != (facts.owner_id if facts else None) \
                    and len(report.questions) < settling_agent.QUESTIONS_PER_DRAIN \
                    and settling_agent.tracked_public(Path(memory_path), (c.entity_id,))[0]:
                answer = await _source_answer(fn, Path(memory_path), c, report, fetch=fetch)
                if answer.ok or c.scope == "source":
                    answers.append((c, answer))
                    continue
            resp = await asyncio.to_thread(fn, messages=build_messages(c, context), web_search=True,
                                           timeout=TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 — one failed lookup never stops the rest
            from api.services import engine_errors

            logger.info(f"web check: a lookup failed ({type(exc).__name__})")
            answers.append((c, Answer(c.item_id, False, "engine_error")))
            if isinstance(exc, (engine_errors.EngineThrottled, engine_errors.EngineExhausted,
                                engine_errors.EngineOverage)):
                break   # a plan limit is a pause: the rest waits for the next run
            continue
        if raw_sink is not None:
            raw_sink(c, resp)
        model = _model_of(resp)
        if model and model not in report.models:
            report.models.append(model)
        queries = searched_queries(resp)
        if not queries_ok(queries, web_settle.queries_for(c)):
            parsed = parse_answer(c, _content(resp)) if not queries else None
            # No search and not sure: counted apart as ``no_search`` (2026-10-19: a real bank's 18 "unsure" could not
            # say whether the engine searched at all). Anything else — a search for something else, or a sure answer
            # from no search — settles nothing.
            answers.append((c, Answer(c.item_id, False, "no_search") if parsed is not None and parsed.reason == "unsure"
                            else Answer(c.item_id, False, "query_strayed")))
            continue
        answers.append((c, parse_answer(c, _content(resp))))
    return answers


def _plan_only(memory_path: Path, todo: list[tuple[web_settle.Candidate, list[str]]], why: str, label: str | None,
               report: Report, *, record: bool = True) -> list[tuple[web_settle.Candidate, list[str]]]:
    """Ruling 54: the settling step runs on the Claude plan only, where what leaves can be held (``settling_agent``): a
    metered key is never spent on it and every other engine has no such path. Said once per question, in the enum the
    rest of ruling 44 uses."""
    if why == "plan":
        return todo
    for c, _ in todo:
        if c.handle is not None or c.scope == "source":
            report.skip("metered_only")
            if record:
                web_settle.record_event(memory_path, action="skip", item_id=c.item_id, entity_id=c.entity_id,
                                        by_kind="sleep", reason="metered_only", engine=label)
    return [(c, ctx) for c, ctx in todo if c.handle is None and c.scope != "source"]


async def run_tail(
    memory_path: Path, settings, *, user_triggered: bool, llm_fn: Callable[..., Any] | None = None,
    engine: tuple[Any, str | None, str] | None = None, today: date | None = None, skip: frozenset[str] = frozenset(),
    report: Report | None = None, fetch=None,
) -> Report:
    """:func:`_run_tail`, the guard's scan of the record never kept past it."""
    from api.services import name_guard

    try:
        return await _run_tail(memory_path, settings, user_triggered=user_triggered, llm_fn=llm_fn, engine=engine,
                               today=today, skip=skip, report=report, fetch=fetch)
    finally:
        name_guard.release()


def _changed_sources(memory_path: Path, memo: dict[str, dict], today: date) -> bool:
    from api.services import settling_agent, source_refresh

    return any(d.reason == "changed" and not source_refresh.walled(d.ref)
               and not _recent(memo, settling_agent.changed_key(memory_path, d), today)
               for d in source_refresh.due(memory_path) or [])


async def _read_changed(fn, memory_path: Path, report: Report, *, by: str, skip: frozenset[str], today: date,
                        memo: dict[str, dict], fetch=None) -> None:
    """Ruling 54a, the update path: what ruling 26 could not read off a tracked public page, the model reads now,
    through ruling 26's own fold. Nothing here is a second refresher: it only fills ``changed``'s gap."""
    from api.services import page_lock, settling_agent, source_refresh

    try:
        planned = await settling_agent.read_changed(
            fn, memory_path, fetch=fetch, skip=skip,
            waiting=lambda key: _recent(memo, key, today),
            attempted=lambda key: memo.__setitem__(key, {"at": today.isoformat(), "outcome": "read"}))
    except Exception as exc:  # noqa: BLE001 — what it could not read keeps waiting for the person's agent
        logger.info(f"web check: a tracked source was not read ({type(exc).__name__})")
        return

    def write(d, obs) -> None:
        with page_lock.page_lock(memory_path):
            _snapshot(memory_path, report, [f"entities/{d.entity_id}.md", f"entities/{d.entity_id}.claims.jsonl"])
            applied = source_refresh.apply(memory_path, entity_id=d.entity_id, ref=d.ref, predicate=d.predicate, obs=obs,
                                           checker_kind=source_refresh.AGENT, label=by, author=by,
                                           trigger="sleep/web-check", today=today)
            for rel in applied.created:
                report.before.setdefault(rel, None)
            report.paths += [p for p in applied.paths if p not in report.paths]
            report.lines += applied.lines

    for d, obs in planned:
        await asyncio.to_thread(write, d, obs)
        report.skip("source_read")


async def _run_tail(
    memory_path: Path, settings, *, user_triggered: bool, llm_fn: Callable[..., Any] | None = None,
    engine: tuple[Any, str | None, str] | None = None, today: date | None = None, skip: frozenset[str] = frozenset(),
    report: Report | None = None, fetch=None,
) -> Report:
    """Look up and settle this run's public-thing questions. Never raises; the caller commits ``report.paths``.
    ``llm_fn``/``engine`` are test seams (a fake search tool); production resolves both here, lazily — no engine is
    resolved, and no registry touched, when there is nothing to look up."""
    from api.services.connectors.base import network_allowed

    report = report if report is not None else Report()
    memory_path = Path(memory_path)
    today = today or date.today()
    cap = int(getattr(settings, "web_check_per_run", DEFAULT_PER_RUN) or 0)
    if cap <= 0:
        report.reason = "off"
        return report
    if not network_allowed():
        report.reason = "gate"
        return report
    facts = await asyncio.to_thread(web_settle.bank_facts, memory_path)
    memo = load_memo(memory_path)
    from api.services import pending_store

    # Off the event loop: a handle question makes the guard scan the whole record (`name_guard`).
    todo, _eligible = await asyncio.to_thread(select, memory_path, facts, memo, today, cap=cap, skip=skip)
    await asyncio.to_thread(source_items, memory_path, facts, already=set(), kinds=report.source_kinds)
    changed = await asyncio.to_thread(_changed_sources, memory_path, memo, today)
    if not todo and not changed:
        report.reason = "nothing"
        return report
    resolved, label, why = engine if engine is not None else await engine_for(settings, user_triggered=user_triggered)
    report.engine = label
    if resolved is None:
        report.reason = why
        for c, _ in todo:
            web_settle.record_event(memory_path, action="skip", item_id=c.item_id, entity_id=c.entity_id,
                                    by_kind="sleep", reason=why, engine=label)
        return report
    todo = _plan_only(memory_path, todo, why, label, report)
    fn = llm_fn or default_llm_fn(resolved)
    answers = await look_up(fn, todo, report, memory_path=memory_path, facts=facts, fetch=fetch, settling=why == "plan")
    by = report.models[0] if report.models else (label or "agent")
    for c, a in answers:
        if a.proposals:
            _take_proposals(memory_path, c, a, report)
        # An engine that never answered (a plan limit, a timeout, a signed-out CLI) looked nothing up: the question is
        # offered again next run, never held for RETRY_DAYS (a plan limit is a pause, not a failure).
        if a.reason != "engine_error":
            memo[c.item_id] = {"at": today.isoformat(), "outcome": "settled" if a.ok else a.reason}
        if not a.ok:
            report.skip(a.reason)
            web_settle.record_event(memory_path, action="skip", item_id=c.item_id, entity_id=c.entity_id,
                                    by_kind="sleep", reason=a.reason, engine=label)
            continue
        _snapshot(memory_path, report, [
            f"entities/{c.entity_id}.md", f"entities/{c.entity_id}.claims.jsonl", pending_store.PENDING_STORE_FILE,
            f"inbox/{c.item_id}.md", f"inbox/{web_settle.SETTLED_DIR}/{c.item_id}.md",
            *([f"entities/{c.other_id}.md", f"entities/{c.other_id}.claims.jsonl"] if c.other_id else [])])
        try:
            done = await asyncio.to_thread(settle_answer, memory_path, c, a, by=by, label=label, facts=facts)
        except web_settle.NotSettleable:
            memo[c.item_id]["outcome"] = "refused"
            report.skip("refused")
            web_settle.record_event(memory_path, action="skip", item_id=c.item_id, entity_id=c.entity_id,
                                    by_kind="sleep", reason="refused", engine=label)
            continue
        facts = web_settle.bank_facts(memory_path)   # a settle may have changed the pending store
        report.settled += 1
        report.settled_items.append(c.item_id)
        report.before[f"episodes/{done.episode_id}.md"] = None   # new: it did not exist before
        report.paths += [p for p in done.paths if p not in report.paths]
        report.lines += done.lines
        web_settle.record_event(memory_path, action="settle", item_id=c.item_id, entity_id=c.entity_id,
                                by_kind="sleep", engine=label)
    if why == "plan" and changed:
        await _read_changed(fn, memory_path, report, by=by, skip=skip, today=today, memo=memo, fetch=fetch)
    save_memo(memory_path, memo)
    return report


def _take_proposals(memory_path: Path, c: web_settle.Candidate, a: Answer, report: Report) -> None:
    """Ruling 36 D5: a link the model found on the record lands as a proposal in the one grouped review."""
    from api.services import settling_agent

    pages = (c.handle.named_id, c.handle.handle_id) if c.handle is not None else (c.entity_id,)
    _snapshot(memory_path, report, [f"entities/{p}.md" for p in pages])
    paths = settling_agent.take_proposals(memory_path, a.proposals, pages)
    report.paths += [p for p in paths if p not in report.paths]
    report.lines += [f"{p}: updated (source: {c.item_id}, trigger: sleep/web-check)" for p in paths]


def settle_answer(memory_path: Path, c: web_settle.Candidate, a: Answer, *, by: str, label: str | None,
                  facts: web_settle.BankFacts | None = None) -> web_settle.Settled:
    """One sure answer settled by its kind's writer: a pair's relation (`web_settle.settle_pair`), else the option or
    the "what is it" answer (`web_settle.settle`)."""
    if c.kind == web_settle.PAIR and c.handle is not None:
        from api.services import public_handle

        return public_handle.settle(memory_path, c.item_id, ref=a.url, quote=a.quote, checker=by,
                                    checker_kind="sleep", origin="sleep", engine=label, facts=facts, tested=c.handle,
                                    confidence=a.confidence if a.confidence is not None
                                    else public_handle.DEFAULT_CONFIDENCE)
    if a.via_source:
        return web_settle.settle(memory_path, c.item_id, ref=a.url, quote=a.quote, option_key=a.option_key,
                                 checker=by, checker_kind="sleep", origin="sleep", engine=label, facts=facts,
                                 via_source=True)
    if c.kind == web_settle.PAIR:
        return web_settle.settle_pair(memory_path, c.item_id, ref=a.url, quote=a.quote, relation=a.relation or "",
                                      checker=by, checker_kind="sleep", origin="sleep", engine=label, facts=facts)
    return web_settle.settle(memory_path, c.item_id, ref=a.url, quote=a.quote, option_key=a.option_key,
                             answer=a.answer, checker=by, checker_kind="sleep", origin="sleep", engine=label,
                             facts=facts)


def scope_name(cycle_id: str | None) -> str:
    return f"sleep:{cycle_id}" if cycle_id else f"web:{uuid.uuid4().hex}"


# --------------------------------------------------------------------------- the dry run (owner brief, 2026-10-16)


async def dry_run(memory_path: Path, settings, *, limit: int, include_recent: bool = False,
                  llm_fn: Callable[..., Any] | None = None, engine: tuple[Any, str | None, str] | None = None,
                  today: date | None = None) -> dict:
    """Run the real engine on the next ``limit`` questions a person-started run would look up and return COUNTS only
    — looked up, would settle, and the reasons by kind — writing nothing: no settle, no memo, no ledger row (the
    engine's usage sink is a no-op), no commit. Not behind ``CICADA_ALLOW_CONNECTOR_FETCH``: a person runs it by hand,
    as a click is never gated; the gate's state is reported. ``include_recent`` re-measures questions a run already
    looked up in the last 30 days (the memo is read, never written)."""
    from api.services import name_guard
    from api.services.connectors.base import network_allowed

    memory_path = Path(memory_path)
    today = today or date.today()
    out: dict[str, Any] = {"gate": "on" if network_allowed() else "off", "eligible": 0, "looked_up": 0,
                           "would_settle": 0, "with_mentions": 0, "with_description": 0, "bare_name_queries": 0,
                           "by_kind": {}}
    facts = await asyncio.to_thread(web_settle.bank_facts, memory_path)
    todo, out["eligible"] = await asyncio.to_thread(select, memory_path, facts, load_memo(memory_path), today,
                                                    cap=max(0, int(limit)), include_recent=include_recent)
    if not todo:
        out["reason"] = "nothing"
        return out
    for c, context in todo:
        out["with_mentions"] += int(web_settle.has_mentions(context))
        out["with_description"] += int(any(line.startswith("Cicada's description: ") for line in context))
        out["bare_name_queries"] += int(not c.category)
    resolved, label, why = engine if engine is not None else await engine_for(settings, user_triggered=True)
    out["engine"] = label
    if resolved is None:
        out["reason"] = why
        return out
    report = Report(engine=label)
    fn = llm_fn or default_llm_fn(resolved, sink=lambda _event: None)
    todo = _plan_only(memory_path, todo, why, label, report, record=False)
    answers = await look_up(fn, todo, report, memory_path=memory_path, facts=facts, settling=why == "plan")
    name_guard.release()
    out["looked_up"] = report.looked_up
    out["settling"] = report.totals()
    for c, a in answers:
        kind = "type_conflict" if c.type_question else c.kind
        row = out["by_kind"].setdefault(kind, {"looked_up": 0, "would_settle": 0, "reasons": {}})
        row["looked_up"] += 1
        if a.ok:
            row["would_settle"] += 1
            out["would_settle"] += 1
        else:
            row["reasons"][a.reason] = row["reasons"].get(a.reason, 0) + 1
    return out


# --------------------------------------------------------------------------- the sweep (owner ruling 2026-10-19)
#
# "Questions like 'Is <a public tool> an AI agent or an AI code editor?' can be solved by an internet search. That's
# not what the inbox is for." Sleep's tail looks up a few questions a run (``run_tail``); the sweep is the one-off pass
# over the backlog already in the inbox, started by the person (``POST /inbox/web-check``, or the dry-run script).
# The same eligibility, query, local context, citation and undo ("Settled by a check") as the tail; the engine is the
# one a run the person starts would use. A dry run writes nothing (no settle, no memo, no ledger row); a real run looks
# up one question at a time — the model call outside any lock — and settles each under the bank's write admission and
# page lock, one commit each, refused while Sleep holds the pages. A plan limit stops it (what settled stays settled).

_SWEEP: dict[str, Any] = {"running": False, "report": None, "started_at": None, "bank": None}
#: Engine failures in a row that stop a sweep (a signed-out CLI, a dead network): the rest waits for the next pass.
SWEEP_ENGINE_FAILURES = 3
#: A dry run's lookups when no limit is given (one plan call each): a measure, never the whole backlog by accident.
SWEEP_DRY_RUN_LIMIT = 20


class _SleepStarted(Exception):
    pass


def sweep_running() -> bool:
    """Is a real sweep settling questions in this process now? (``/sleep/status`` → ``inboxTidy``: an updater that
    restarts the backend waits for it, as for the tidy.)"""
    return bool(_SWEEP.get("running"))


def sweep_status() -> dict:
    """The running (or last) real sweep's counts — ids never, text never."""
    return {"running": bool(_SWEEP.get("running")), "report": _SWEEP.get("report"),
            "started_at": _SWEEP.get("started_at")}


def start_sweep(memory_path: Path, settings, *, limit: int | None = None, include_recent: bool = False) -> bool:
    """Start a real sweep in the background; False when one is already running. The flag is set synchronously so two
    quick requests never start two; the task is kept so it is never collected mid-run."""
    if _SWEEP.get("running"):
        return False
    _SWEEP["running"] = True
    _SWEEP["task"] = asyncio.get_running_loop().create_task(
        sweep(memory_path, settings, dry_run=False, limit=limit, include_recent=include_recent))
    return True


async def _settle_admitted(memory_path: Path, c: web_settle.Candidate, a: Answer, *, by: str,
                           label: str | None) -> list[str]:
    """One settle and its own commit, under the bank's write admission and page lock — the model call already made.
    An edit already on a page it rewrites is committed apart first, never as this check's (``web_settle.commit_sync``).
    Raises :class:`_SleepStarted` when Sleep holds the pages, ``web_settle.NotSettleable`` when it no longer may."""
    from api.services import git_service, page_lock, write_admission

    def work() -> list[str]:
        with page_lock.page_lock(memory_path):
            before = git_service.snapshot_dirty_sync(memory_path)
            done = settle_answer(memory_path, c, a, by=by, label=label, facts=web_settle.bank_facts(memory_path))
            message = web_settle.commit_message("Web check", done.lines, authors=[by], engine=label)
            web_settle.commit_sync(memory_path, message, done.paths, before=before)
            return done.paths

    return await write_admission.run_admitted(memory_path, lambda: asyncio.to_thread(work), refuse=_SleepStarted)


def _sweep_stop(a: Answer, failures: int) -> str | None:
    """Why the sweep stops after this answer: a plan limit (a pause), or the engine failing again and again."""
    from api.services import agent_engine

    if a.reason != "engine_error":
        return None
    if agent_engine.breaker_reason():
        return "plan_limit"
    return "engine" if failures >= SWEEP_ENGINE_FAILURES else None


async def sweep(memory_path: Path, settings, *, dry_run: bool = True, limit: int | None = None,
                include_recent: bool = False, llm_fn: Callable[..., Any] | None = None,
                engine: tuple[Any, str | None, str] | None = None, today: date | None = None,
                on_lookup: Callable[[web_settle.Candidate, list[str], Answer], None] | None = None,
                raw_sink: Callable[[web_settle.Candidate, Any], None] | None = None) -> dict:
    """Look up the backlog's public-thing questions and (unless ``dry_run``) settle what a search answers (a dry run
    looks up at most :data:`SWEEP_DRY_RUN_LIMIT` unless given a ``limit``). Returns
    COUNTS only: the inbox census (what a lookup may answer, and why the rest stays — ``web_settle.census``), how many
    were eligible, looked up, settled (or would settle), and the reasons by kind. ``limit`` caps the lookups (one
    engine call each); ``include_recent`` also looks up questions a run looked up in the last 30 days. A person starts
    it, so the connector gate is reported, never applied (a click is never gated). ``on_lookup`` (the dry-run script's
    ``--trace``) is told each looked-up question, its context and its answer; ``raw_sink`` (``--trace-raw``) each raw
    engine response. Never raises."""
    from api.services import agent_engine, sleep_cycle
    from api.services.connectors.base import network_allowed

    memory_path = Path(memory_path)
    today = today or date.today()
    if dry_run and limit is None:
        limit = SWEEP_DRY_RUN_LIMIT
    facts = await asyncio.to_thread(web_settle.bank_facts, memory_path)
    out: dict[str, Any] = {"dry_run": dry_run, "gate": "on" if network_allowed() else "off", "eligible": 0,
                           "looked_up": 0, "settled": 0, "would_settle": 0, "by_kind": {},
                           "census": await asyncio.to_thread(web_settle.census, memory_path, facts)}
    if not dry_run:
        _SWEEP.update(running=True, report=out, started_at=_now_iso(), bank=str(memory_path))
    try:
        if not dry_run and not (memory_path / ".git").exists():
            out["stopped"] = "no_git"
            return out
        memo = load_memo(memory_path)
        cap = max(0, int(limit)) if limit is not None else 10 ** 6
        todo, out["eligible"] = await asyncio.to_thread(select, memory_path, facts, memo, today, cap=cap,
                                                        include_recent=include_recent)
        if not todo:
            out["reason"] = "census_only" if cap == 0 else "nothing"
            return out
        resolved, label, why = engine if engine is not None else await engine_for(settings, user_triggered=True)
        out["engine"] = label
        if resolved is None:
            out["reason"] = why
            return out
        report = Report(engine=label)
        todo = _plan_only(memory_path, todo, why, label, report, record=not dry_run)
        if why == "metered":
            # Each lookup is money on the person's key: one click reads at most what one run may (G237, ruling 63).
            per_run = max(0, int(getattr(settings, "web_check_per_run", DEFAULT_PER_RUN) or 0))
            if len(todo) > per_run:
                todo, out["capped_at"] = todo[:per_run], per_run
        fn = llm_fn or default_llm_fn(resolved, sink=(lambda _event: None) if dry_run else None)
        failures = 0
        with agent_engine.use_scope(f"web-sweep:{memory_path.name}"):
            for c, context in todo:
                if not dry_run and sleep_cycle.get_sleep_state().status == "running":
                    out["stopped"] = "sleep_running"
                    break
                (_c, a), = await look_up(fn, [(c, context)], report, raw_sink=raw_sink, memory_path=memory_path,
                                         facts=facts, settling=why == "plan")
                out["settling"] = report.totals()
                out["looked_up"] = report.looked_up
                if on_lookup is not None:
                    on_lookup(c, context, a)
                kind = "type_conflict" if c.type_question else c.kind
                done_key = "would_settle" if dry_run else "settled"
                row = out["by_kind"].setdefault(kind, {"looked_up": 0, done_key: 0, "reasons": {}})
                row["looked_up"] += 1
                failures = failures + 1 if a.reason == "engine_error" else 0
                if not dry_run and a.reason != "engine_error":
                    memo[c.item_id] = {"at": today.isoformat(), "outcome": "settled" if a.ok else a.reason}
                    save_memo(memory_path, memo)
                if not a.ok:
                    row["reasons"][a.reason] = row["reasons"].get(a.reason, 0) + 1
                    if not dry_run:
                        web_settle.record_event(memory_path, action="skip", item_id=c.item_id, entity_id=c.entity_id,
                                                by_kind="sleep", reason=a.reason, engine=label)
                    stop = _sweep_stop(a, failures)
                    if stop:
                        out["stopped"] = stop
                        break
                    continue
                if dry_run:
                    row[done_key] += 1
                    out["would_settle"] += 1
                    continue
                by = report.models[0] if report.models else (label or "agent")
                try:
                    await _settle_admitted(memory_path, c, a, by=by, label=label)
                except _SleepStarted:
                    out["stopped"] = "sleep_running"
                    break
                except web_settle.NotSettleable:
                    memo[c.item_id]["outcome"] = "refused"
                    save_memo(memory_path, memo)
                    row["reasons"]["refused"] = row["reasons"].get("refused", 0) + 1
                    continue
                row[done_key] += 1
                out["settled"] += 1
                web_settle.record_event(memory_path, action="settle", item_id=c.item_id, entity_id=c.entity_id,
                                        by_kind="sleep", engine=label)
        if out["settled"] and not dry_run:
            await _refresh_state_admitted(memory_path, settings)
        return out
    except Exception as exc:  # noqa: BLE001 — never raises: what settled stays settled, the rest waits
        logger.warning(f"web sweep stopped: {type(exc).__name__}")
        out["stopped"] = "error"
        return out
    finally:
        from api.services import name_guard

        name_guard.release()
        if not dry_run:
            _SWEEP["running"] = False
            _SWEEP["report"] = out
        logger.info(f"Web sweep{' (dry run)' if dry_run else ''}: {out.get('looked_up', 0)} looked up, "
                    f"{out.get('settled', 0) or out.get('would_settle', 0)} "
                    f"{'would settle' if dry_run else 'settled'}"
                    + (f"; stopped ({out['stopped']})" if out.get("stopped") else ""))


async def _refresh_state_admitted(memory_path: Path, settings) -> None:
    """``_state.md`` after the sweep's settles: ``state_dictionary.refresh_admitted`` (G183)."""
    from api.services import state_dictionary

    await state_dictionary.refresh_admitted(memory_path, settings)


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")
