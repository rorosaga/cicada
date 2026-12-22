"""R-E14 — Stage-1 and Stage-2 output schemas, built from the rails.

One module for both plan engines so the enums can never drift from the
anti-pollution rails they enforce: entity types come from
``PRODUCIBLE_ENTITY_TYPES`` (no ``deadline``, no ``media`` — G17) and decay
classes from ``AGENT_PRODUCIBLE_DECAY_CLASSES`` (never ``evergreen`` — G66),
never from a literal list here. The post-hoc rails
(``entity_extractor.sanitize_decay_class``, the create-branch check) stay
authoritative; a schema is a first filter that saves a wasted retry.

Two dialects:

* ``strict=False`` — Claude's ``--json-schema`` (draft-07). Every key the
  prompt names is declared except the deprecated ``description`` (the prompt
  itself calls it optional, kept for backward compatibility — the open
  ``additionalProperties`` below still lets it through), ``evidence_quote``
  included (G118: a declared,
  typed field degrades fewer relationships to ``reasoning``), and
  ``additionalProperties`` stays true so a key the prompt adds later survives
  (the field-stripping fear recorded beside ``agent_engine.SCHEMA_BY_SHAPE``).
  No ``maxLength``: an over-long quote would cost a schema retry, and the
  G118 locator already copes with length.
* ``strict=True`` — OpenAI structured outputs via ``codex exec
  --output-schema``: every object ``additionalProperties: false`` and
  ``required`` equal to all of its keys, optional values as nullable —
  verified live on codex-cli 0.154.0 (R2 §2.3: valid JSON, 5/5 evidence
  quotes exact).
"""
from __future__ import annotations

from api.models.schemas import AGENT_PRODUCIBLE_DECAY_CLASSES, PRODUCIBLE_ENTITY_TYPES, DecayClass

DRAFT_07 = "http://json-schema.org/draft-07/schema#"

#: The answer shapes a plan engine can be TOLD (2026-11-24). A call states the one its caller parses
#: (``resolve_llm_fn(..., shape=...)``); a call that names none is only told to answer JSON. The label a call carries
#: (``stage``) never picks one: it picks the model tier, the plan guard and the metering, and a second judge reusing the
#: first one's label for its tier was forced into the first one's answer (the same-name judge on a plan: its
#: ``people`` / ``verdict`` answers came back as ``{"decision": "same", "reason": "<the real answer as a string>"}``).
#: ``pair``: Stage 2's one-pair ``decision`` / batch ``decisions`` (:func:`disambiguation_schema`). ``extraction`` and
#: ``quick_read``: Stage 1's, and the quick read after capture (G207), which the engines treat on their own terms.
#: ``ask``: Ask's answer (mcp_speed, 2026-12-02), told only to a provider's own API (:data:`API_SCHEMA_BY_SHAPE`).
SHAPES = ("pair", "extraction", "quick_read", "ask")

#: Ask's answer, closed as a provider's structured output needs (every object ``additionalProperties: false``).
#: ``used_conversations`` stays optional: an answer that leaves it out cites every conversation it was shown
#: (``ask_service.answer_query``), as before.
ASK_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "confidence": {"type": "number"},
        "used_entities": {"type": "array", "items": {"type": "string"}},
        "used_conversations": {"type": "array", "items": {"type": "string"}},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answer", "confidence", "used_entities", "gaps"],
    "additionalProperties": False,
}

#: The shapes a provider's own API is told as a structured output (``output_config.format``), so its reply always
#: parses. mcp_speed (2026-12-02): on the owner's key a Sonnet answer to Ask that was not readable JSON was thrown away
#: and asked again, a 12 s call lost before a 9 s one (the log shows the same loss ten times since October). Only a
#: schema written to the API's limits is listed; the plan engines' tables are their own (``agent_engine``,
#: ``codex_engine``).
API_SCHEMA_BY_SHAPE: dict[str, dict] = {"ask": ASK_SCHEMA}


def check_shape(shape: str | None) -> str | None:
    """``shape`` as a call may state it: one of :data:`SHAPES` or nothing. Anything else is a bug at the call site."""
    if shape is not None and shape not in SHAPES:
        raise ValueError(f"unknown answer shape {shape!r}: one of {', '.join(SHAPES)}")
    return shape


def entity_types() -> list[str]:
    return sorted(t.value for t in PRODUCIBLE_ENTITY_TYPES)


def decay_classes() -> list[str]:
    return sorted(c.value for c in AGENT_PRODUCIBLE_DECAY_CLASSES)


def _object(properties: dict, required: list[str], *, strict: bool) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if strict else required,
        "additionalProperties": not strict,
    }


def extraction_schema(*, strict: bool) -> dict:
    text = {"type": "string"}
    texts = {"type": "array", "items": {"type": "string"}}
    history = _object({"date": text, "event": text}, ["date", "event"], strict=strict)
    link = _object({"url": text, "title": text, "note": text}, ["url"], strict=strict)
    decay = ({"type": ["string", "null"], "enum": [*decay_classes(), None]} if strict
             else {"type": "string", "enum": decay_classes()})
    quote = {"type": ["string", "null"]} if strict else {"type": "string"}
    # ROR-129: a fact's own class, any of the four, on every fact (the page rail "never evergreen" stays for
    # `decay_class` above).
    fact_classes = [c.value for c in DecayClass]
    fact_class = ({"type": ["string", "null"], "enum": [*fact_classes, None]} if strict
                  else {"type": "string", "enum": fact_classes})
    website = {"type": ["string", "null"]} if strict else {"type": "string"}   # G61 S3-b: company/tool/project only
    # Ruling 42 (`application_page`): an event or program the person acted on; checked against the conversation.
    application = _object({"status": text, "by": text}, ["status"], strict=strict)
    if strict:
        application = {**application, "type": ["object", "null"]}
    entity = _object({
        "name": text,
        "type": {"type": "string", "enum": entity_types()},
        "aliases": texts,
        "summary": text,
        "key_facts": texts,
        "history_entries": {"type": "array", "items": history},
        "links": {"type": "array", "items": link},
        "open_questions": texts,
        "tags": texts,
        "confidence": {"type": "number"},
        "decay_class": decay,
        "website": website,
        "application": application,
        "ask_person": website,   # optional text, nullable when strict
    }, ["name", "type"], strict=strict)
    relationship = _object(
        {"source": text, "target": text, "label": text, "evidence_quote": quote, "fact_class": fact_class, "replaces": quote},
        ["source", "target", "label", "fact_class"], strict=strict,
    )
    value = _object(
        {"entity": text, "attribute": text, "value": text, "evidence_quote": quote, "fact_class": fact_class, "replaces": quote},
        ["entity", "attribute", "value", "fact_class"], strict=strict,
    )
    root = _object({
        "entities": {"type": "array", "items": entity},
        "relationships": {"type": "array", "items": relationship},
        "values": {"type": "array", "items": value},
    }, ["entities", "relationships"], strict=strict)
    return root if strict else {"$schema": DRAFT_07, **root}


def disambiguation_schema(*, strict: bool) -> dict:
    """The Codex twin of ``agent_engine.SCHEMA_BY_SHAPE["pair"]`` (a literal there): a one-pair
    ``decision`` or a batch's ``decisions``."""
    from api.services import entity_relations

    words = ["same", "different", "unsure", "related"]
    decision = {"type": "string", "enum": words}
    reason = {"type": ["string", "null"]} if strict else {"type": "string"}
    # 2026-10-29: a ``related`` answer names its relation (`entity_relations.RELATIONS`); any other leaves it out.
    kinds = list(entity_relations.RELATIONS)
    relation = ({"type": ["string", "null"], "enum": [*kinds, None]} if strict
                else {"type": "string", "enum": kinds})
    # Several candidates in one call (2026-10-20, `entity_resolver._llm_judge_batch`): a decision per entry. A
    # one-pair answer leaves `decisions` null, a batch answer `decision`; strict mode needs every key, so both are
    # nullable there.
    row = _object({"entry": {"type": "integer"}, "decision": decision, "relation": relation, "reason": reason},
                  ["entry", "decision"], strict=strict)
    if strict:
        return _object({"decision": {"type": ["string", "null"], "enum": [*words, None]}, "relation": relation,
                        "reason": reason, "decisions": {"type": ["array", "null"], "items": row}}, [], strict=True)
    return _object({"decision": decision, "relation": relation, "reason": reason,
                    "decisions": {"type": "array", "items": row}}, [], strict=False)
