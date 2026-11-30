"""The four roles of a Sleep, and the one table that says which role each model call plays (owner 2026-11-30).

The owner, on the Sleep model selector: "it should be smth in the sleep model selector, like the
reading/thinking/executor agent and the writing one ... establish good roles that make sense and ... we should easily be
able to choose what agent from where does what." Before this a Sleep had one engine and two model slots (the main model
and the small "disambiguation" one), and which stage ran on which was written at each call site.

* **Reader** reads what came in: conversations, saves, meetings, recordings and links.
* **Writer** writes page prose: a page rewritten after new facts, In short, a book's one line, a source-grounded rewrite.
* **Judge** makes the short decisions: is this name that page, which value stands, is this fact already said, the
  inbox's tending, skills.
* **Researcher** is everything that leaves the memory: the web check and web context. (Cicada's own agent is the same
  role; its sessions are not ``llm_call`` rows, so it has no stage here.)

This module is the table and nothing else, so far: **no call is routed by it yet**. What it serves today is reading: a
run's cost by role (``cycle_usage``) and what each role runs on under the current choice (``GET /sleep/engine``). A stage a
call site names that this table does not know fails ``test_engine_roles`` (the gate), so a new model step cannot ship
without a role. Ask and the inbox's catch-up chat are the person's own questions, not a Sleep role (:data:`OUTSIDE`).
"""
from __future__ import annotations

READER, WRITER, JUDGE, RESEARCHER = "reader", "writer", "judge", "researcher"
#: In the order the selector lists them.
ROLES = (READER, WRITER, JUDGE, RESEARCHER)

#: Every ``stage`` a model call is made under (``providers.resolve_llm_fn(stage=…)``, the ledger's own label) -> its role.
ROLE_BY_STAGE: dict[str, str] = {
    # Reader
    "extraction": READER, "quick_read": READER, "enrichment": READER, "media_read": READER, "meeting_speakers": READER,
    # Writer
    "merge": WRITER, "in_short": WRITER, "book_why": WRITER, "rewrite": WRITER,
    # Judge
    "disambiguation": JUDGE, "conflict": JUDGE, "fact_fold": JUDGE, "value_match": JUDGE, "inbox_tend": JUDGE,
    "skills": JUDGE, "revision_pair": JUDGE, "dedup": JUDGE, "same_name_sweep": JUDGE,
    # Researcher
    "web_check": RESEARCHER, "web_context": RESEARCHER,
}

#: Model calls the person starts by asking something: never a Sleep role, never in a run's cost by role.
OUTSIDE = frozenset({"ask", "catchup"})

#: The model slot each role reads under today's two-slot choice: ``main`` (the engine's model) or ``small`` (its
#: "disambiguation" model). A statement of what the code does now, pinned by the test against the ledger's own split; a
#: second look by the main model (a doubt a Judge step re-reads) is the Judge's work on the Reader's slot.
SLOT_TODAY: dict[str, str] = {READER: "main", WRITER: "main", JUDGE: "small", RESEARCHER: "main"}


def role_of(stage: str | None) -> str | None:
    """The role a stage plays, or None for a call outside a Sleep (:data:`OUTSIDE`) or a label nobody mapped."""
    return ROLE_BY_STAGE.get(str(stage or ""))
