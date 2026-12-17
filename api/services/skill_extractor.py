"""Stage 4: Pattern Detection & Skill Extraction.

The job here is to find procedural patterns — preferences, workflows, recurring
relationships — that span multiple conversations. Unlike the earlier version
this gets the actual change data and entity co-occurrence graph so it can spot
patterns rather than rubber-stamping the first thing the model guesses.
"""

import json

from loguru import logger


def _litellm():
    """litellm, imported when a model is first called, never at import time."""
    from api.services import price_supplement

    return price_supplement.load_litellm()


def __getattr__(name: str):
    if name == "litellm":
        mod = _litellm()
        globals()["litellm"] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

from api.config import Settings
from api.services import engine_errors, json_parse
from api.services.providers import resolve_llm_fn

# One request in two messages (2026-10-16 perf): the fixed instructions as the system message — the same bytes every
# call, so an engine's prompt cache serves them — and this cycle's changes as the user message.
SKILL_DETECTION_RULES = """You are reading what changed in a person's knowledge graph, to find how this person works.

A skill is something an agent could follow next time to work the way this person does: a sequence they keep repeating, or
a choice they keep making.
   Examples: "Always checks GitHub before answering questions about projects."
             "Prefers concise summaries over detailed explanations."
It is not a fact about them: what they do, know or use, where they work, who they work with or what comes up together is
already on a page, and is no skill however often it is said.
Nor is how their notes or links happen to be filed.

Output valid JSON:
{
  "skills": [
    {
      "name": "What to do, or how they like it done",
      "description": "1-2 sentence procedural description written as an instruction or observation",
      "evidence_entities": ["Entity A", "Entity B"],
      "confidence": 0.7
    }
  ]
}

Only extract skills with clear evidence from multiple conversations. Do not speculate. If there is no strong pattern, return {"skills": []}."""

SKILL_DETECTION_INPUT = """ENTITY CHANGES THIS CYCLE:
{changes}

FREQUENTLY CO-OCCURRING ENTITIES (appeared together in 3+ conversations):
{cooccurrences}

RELATED EXISTING ENTITIES:
{existing}"""

COOCCURRENCE_MIN_COUNT = 3
MAX_CHANGES_IN_PROMPT = 40
MAX_EXISTING_IN_PROMPT = 30
EXISTING_BODY_CHAR_BUDGET = 1200


async def detect_patterns(
    changes: list[dict],
    existing: list[dict],
    settings: Settings,
    episode_cooccurrences: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Detect recurring patterns across entities and emit skill entities."""
    if not changes:
        return []

    cooccurrences = _build_frequent_cooccurrences(episode_cooccurrences or {})
    change_payload = _format_changes(changes)
    existing_payload = _format_existing(existing, changes)

    prompt = SKILL_DETECTION_INPUT.format(
        changes=change_payload,
        cooccurrences=_format_cooccurrences(cooccurrences),
        existing=existing_payload,
    )

    try:
        # Route through the provider factory (CQA-H3) so llm_mode="local"
        # (ollama) and consolidation_model overrides apply here too — the
        # completion callable stays litellm.acompletion, so this is still an
        # async call, byte-identical when neither override is configured.
        completion = _litellm().acompletion
        llm_fn = resolve_llm_fn(
            settings, model=settings.effective_consolidation_model,
            completion=completion, stage="skills",
        )
        response = await llm_fn(
            messages=[{"role": "system", "content": SKILL_DETECTION_RULES}, {"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        parsed = json_parse.parse_json_object(content)
        return parsed.get("skills", [])
    except engine_errors.EngineError:
        # G74(a), M2: an ENGINE failure is not "no patterns found" — returning
        # [] here let a partial throttle silently skip Stage 4 for the whole
        # cycle while it still committed and reported "Completed". Propagate
        # so the cycle stops with the episode queue intact.
        raise
    except Exception as e:
        logger.error(f"Skill extraction failed: {type(e).__name__}: {e}")
        return []


# ---------- Formatting helpers ----------


def _build_frequent_cooccurrences(
    episode_cooccurrences: dict[str, list[str]],
) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for names in episode_cooccurrences.values():
        unique = list(dict.fromkeys(names))  # preserve order, drop duplicates
        for i, a in enumerate(unique):
            for b in unique[i + 1:]:
                pair = tuple(sorted([a, b]))
                counts[pair] = counts.get(pair, 0) + 1
    return {pair: c for pair, c in counts.items() if c >= COOCCURRENCE_MIN_COUNT}


def _format_cooccurrences(pairs: dict[tuple[str, str], int]) -> str:
    if not pairs:
        return "(none)"
    lines = []
    for (a, b), count in sorted(pairs.items(), key=lambda kv: -kv[1]):
        lines.append(f"- {a} + {b}: {count} conversations")
    return "\n".join(lines[:30])


def _format_changes(changes: list[dict]) -> str:
    payload = []
    for change in changes[:MAX_CHANGES_IN_PROMPT]:
        entity = change.get("entity", {}) or {}
        payload.append({
            "name": entity.get("name", change.get("id", "unknown")),
            "type": entity.get("type"),
            "action": change.get("action"),
            "description": (entity.get("description") or "")[:320],
            "history_entries": entity.get("history_entries", []) or [],
        })
    return json.dumps(payload, indent=2)


def _format_existing(existing: list[dict], changes: list[dict]) -> str:
    """Include related existing entities with real content, not just names.

    An installed agent skill's page (``tags: [agent-skill]``, ``skill_tag``) is
    left out: it is a tool the person chose, and the extractor must never mistake
    it for a pattern it found."""
    from api.services.claims import strip_claims_block
    from api.services.skill_tag import is_agent_skill

    existing = [e for e in existing if not is_agent_skill(e.get("frontmatter"))]
    touched_ids = {c["id"] for c in changes if "id" in c}
    related: list[dict] = []
    for entity_data in existing:
        if entity_data["id"] in touched_ids:
            related.append(entity_data)
    if not related:
        related = existing[:MAX_EXISTING_IN_PROMPT]

    lines = []
    for entity_data in related[:MAX_EXISTING_IN_PROMPT]:
        fm = entity_data.get("frontmatter", {}) or {}
        name = fm.get("name", entity_data.get("id", "unknown"))
        etype = fm.get("type", "unknown")
        body = strip_claims_block(entity_data.get("body"))[:EXISTING_BODY_CHAR_BUDGET]
        lines.append(f"### {name} ({etype})\n{body}")
    return "\n\n".join(lines) if lines else "(none)"
