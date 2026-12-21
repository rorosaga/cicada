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

This module is the table, and since step b the one function the provider door asks which model a role's stage runs on
(:func:`model_for`). A stage a call site names that this table does not know fails ``test_engine_roles`` (the gate), so a
new model step cannot ship without a role. Ask and the inbox's catch-up chat are the person's own questions, not a Sleep
role (:data:`OUTSIDE`).

**What a choice means.** An engine has two models, its main one and its light one, and which a step reads with is the
code's decision (a short decision or a one-line read on the light model, a second look on the main one). The **Reader's**
choice is the main model (the stored ``model``); the **Judge's** is the light one (the stored ``disambiguation_model``):
the two slots that existed before roles, meaning exactly what they meant. The **Writer** and the **Researcher** each have a
slot of their own (``roles.<role>.model`` in the ``sleep-engine`` pref), and with none stored they follow the Reader's
model as before. A role's own choice routes only the stages where that role does its main work (:data:`ROUTED_STAGES`):
a step the code reads on the light model stays there, so choosing a Writer never makes a one-line summary dearer, and a
second look by the main model is never moved by any role (it is the measured guard on a light judge's answer).
Same source only, so far: a role picks another model of the engine the Reader runs on, never another sign-in or key.
"""
from __future__ import annotations

READER, WRITER, JUDGE, RESEARCHER = "reader", "writer", "judge", "researcher"
#: In the order the selector lists them.
ROLES = (READER, WRITER, JUDGE, RESEARCHER)

#: Every ``stage`` a model call is made under (``providers.resolve_llm_fn(stage=…)``, the ledger's own label) -> its role.
ROLE_BY_STAGE: dict[str, str] = {
    # Reader
    "extraction": READER, "quick_read": READER, "fact_class": READER, "enrichment": READER, "media_read": READER, "look_read": READER, "group_suggest": READER, "group_sort": READER, "meeting_speakers": READER,
    "working_rules": READER,
    # Writer
    "merge": WRITER, "in_short": WRITER, "book_why": WRITER, "rewrite": WRITER,
    "merge_light": WRITER,   # the light tier's rewrite (`writer_tier`): shadow only, so far
    # Judge
    "disambiguation": JUDGE, "conflict": JUDGE, "fact_fold": JUDGE, "value_match": JUDGE, "inbox_tend": JUDGE,
    "skills": JUDGE, "revision_pair": JUDGE, "dedup": JUDGE, "same_name_sweep": JUDGE,
    # Researcher
    "web_check": RESEARCHER, "web_context": RESEARCHER,
}

#: Model calls the person starts by asking something: never a Sleep role, never in a run's cost by role.
#: ``harness_agent`` is Cicada's own agent working a question in a harness's session: named in the training record (G283) only.
OUTSIDE = frozenset({"ask", "catchup", "harness_agent"})

#: The model slot each role reads under today's two-slot choice: ``main`` (the engine's model) or ``small`` (its
#: "disambiguation" model). A statement of what the code does now, pinned by the test against the ledger's own split; a
#: second look by the main model (a doubt a Judge step re-reads) is the Judge's work on the Reader's slot.
SLOT_TODAY: dict[str, str] = {READER: "main", WRITER: "main", JUDGE: "small", RESEARCHER: "main"}


#: The stages a role's own stored choice routes. Every other stage keeps the model its call site picks (the engine's
#: main or light one): ``in_short`` and ``book_why`` are the Writer's work on the light model, by code.
ROUTED_STAGES: dict[str, tuple[str, ...]] = {
    WRITER: ("merge", "rewrite"),
    RESEARCHER: ("web_check", "web_context"),
}
#: The roles with a stored slot of their own, and the existing engine field each other role's choice is.
CHOOSABLE = tuple(ROUTED_STAGES)
SLOT_FIELD: dict[str, str] = {READER: "model", JUDGE: "disambiguation_model"}
_ROLE_OF_ROUTED = {stage: role for role, stages in ROUTED_STAGES.items() for stage in stages}


def chosen(settings) -> dict[str, str]:
    """``{role: model}`` for each role the person chose a model for, as the resolver put it on ``settings``
    (``role_models``; ``engine_select._model_overrides`` reads the stored pref for the mode that wrote it). Empty for a
    stand-in with no such field, so a caller that never resolved an engine routes nothing."""
    raw = getattr(settings, "role_models", None)
    if not isinstance(raw, dict):
        return {}
    return {role: str(model).strip() for role, model in raw.items()
            if role in CHOOSABLE and isinstance(model, str) and model.strip()}


def model_for(settings, stage: str | None) -> str:
    """The model the person chose for the role ``stage`` plays, or ``""``: no choice, a stage a choice does not route,
    or a call outside a Sleep. The provider door asks this once for every engine family, before the engine's own
    main-or-light pick; ``""`` leaves that pick exactly as it was."""
    role = _ROLE_OF_ROUTED.get(str(stage or ""))
    return chosen(settings).get(role, "") if role else ""


def same_source(main: str, model: str) -> bool:
    """On a key: is ``model`` billed to the key ``main`` is? A role never reaches another provider's key by a stored
    model id (the person may not hold it, and it is another bill). A plan's ids are its own tool's, so always true there."""
    from api.services.connections import byok

    return byok.provider_for_model(model) == byok.provider_for_model(main)


def role_of(stage: str | None) -> str | None:
    """The role a stage plays, or None for a call outside a Sleep (:data:`OUTSIDE`) or a label nobody mapped."""
    return ROLE_BY_STAGE.get(str(stage or ""))
