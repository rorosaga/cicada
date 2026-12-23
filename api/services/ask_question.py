"""The open question that may stand under an answer in Cicada's own Ask (ruling 120, owner 2026-12-22; G115, G98).

A question comes up in conversation about its own subject, and Ask is a conversation. The backend chooses it, never the
app: :func:`mcp_tools.questions_about`, the check behind an agent's ``cicada_check_nudges(mode="ask")``, over the
person's words and the pages the answer cites. One question at most, and none is the usual case.

Only its id crosses the wire: the app holds the question already (``GET /inbox``) and answers it there. ``gaps`` names
the answer's own "not in memory" lines that say the same thing, which the app leaves out while the question shows, so
nothing is said twice.

A fading question shown here is not counted as an offer (`fading_offers`): Ask is not captured, so counting it would
park a page because the person asked about it.

Engine-free and derived on read. It never costs the answer: any fault is no question."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from api.services import inbox_ask_gate, text_fold

logger = logging.getLogger(__name__)

#: A gap line says what a question asks when they share this many subject words, and that share of the shorter one.
SAME_WORDS = 2
SAME_SHARE = 0.5
#: How a gap says "not here"; no part of what it is about, so never counted as its words.
GAP_FRAME = text_fold.subject_terms("No record, entry or mention in the memory; it does not say whether.")


def for_answer(memory_path: Path, query: str, result: dict, *, skip: Iterable[str] = ()) -> dict | None:
    """``{"id", "gaps"}`` for the question that belongs under ``result``, or None. ``skip``: the questions this
    conversation has shown already."""
    if result.get("failure") or not str(query or "").strip():
        return None
    from api.services import catchup_queue, inbox_service, mcp_tools

    pages = {str(c.get("entity_id") or "") for c in result.get("citations") or []} - {""}
    try:
        rows = mcp_tools.questions_about(Path(memory_path), query, pages, today=str(date.today()), skipped=frozenset(skip))
        if not rows:
            return None
        # Only one the app may ask (`HomeQuestions.askable`, whose server copy this is): a conflict whose values can all
        # be true is shown in the list and never asked, and the next question about the subject stands here instead.
        served = {item.id: item for item in inbox_service.load_inbox(Path(memory_path))}
        row = next((r for r in rows if r[1] in served and catchup_queue.askable(served[r[1]])), None)
        if row is None:
            return None
        _rank, item_id, fm, *_ = row
        fm = inbox_ask_gate.with_page_names(Path(memory_path), fm)
        asked = catchup_queue.ask_text(served[item_id])   # what the person reads, not the stored wording
        return {"id": item_id, "gaps": [g for g in result.get("gaps") or [] if says_the_same(fm, asked, g)]}
    except Exception as exc:  # noqa: BLE001 - the answer is written; a question is never worth losing it
        logger.warning("no question under an answer: %s", type(exc).__name__)
        return None


def says_the_same(fm: dict, question: str, gap: str) -> bool:
    """Does the "not in memory" line say what the question asks? It must name the question's page, when the question
    does, and share what is asked, not only the page's name, which every line about it carries. A question about a name
    has two sides, so part of the name is enough there. By words alone: tried by meaning on 2026-12-22 (20 made-up lines,
    both search models), "where <name> lives" came as close to "who is <name>?" as "who <name> is", and a line kept
    twice costs less than one the person never sees."""
    asked = text_fold.subject_terms(question)
    said = text_fold.subject_terms(str(gap or "")) - GAP_FRAME
    # The page's name as the person reads it: its id can be an older or made-up name, whose words are no part of it.
    names = inbox_ask_gate.names({**fm, "entity_id": ""}) or inbox_ask_gate.names(fm)
    own = {t for name in names for t in text_fold.subject_terms(name)}
    shared = asked & said
    about_a_name = str(fm.get("kind") or "") in inbox_ask_gate.IDENTITY_KINDS
    if about_a_name:
        same_page = bool(shared & own)
    else:
        same_page = inbox_ask_gate.named_in(fm, gap) or not inbox_ask_gate.named_in(fm, question)
    if not same_page:
        return False
    return bool(shared - own) and len(shared) >= max(SAME_WORDS, SAME_SHARE * min(len(asked), len(said)))
