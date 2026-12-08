"""Which agent it was, by name: the one helper every surface reads (ruling 106, owner 2026-12-08).

Owner 2026-12-08: "when you respond or any agent uses cicada to reference smth about another agent/s it would be good
to call them by the name, claude, chatgpt, gemini, etc." So wherever Cicada tells a person or an agent about a past
conversation or a write that came from an agent, it names the harness or app it came from (Claude Code, Codex,
ChatGPT, Gemini, Cursor, Claude…), with the model when the record holds it ("Claude Code (Opus)"), and never "an
agent". When the record does not say which, it says so: "an unknown agent".

This is not the rail "copy never names a provider as doing a job": that one is about Cicada's own UI claiming a
provider does Cicada's work. This names where a conversation happened or who wrote a line, from the episode's own
``harness`` (or a relayed app's, an export's, a memory import's) and its last agent turn's ``model``. Nothing is
guessed: a name the record does not hold is never filled in. The person stays "you"; Cicada's own agent stays
"Cicada" (its callers say so before they reach here).

Every reader of a harness id calls :func:`name`; every reader of an episode calls :func:`of_episode`. The labels are
``source_overview.HARNESS_LABELS`` (the one harness→name map) except its ``unknown`` row, which names a Sources card
("Other agents"), not an agent.
"""
from __future__ import annotations

import re
from pathlib import Path

#: The words for an agent whose harness the record does not name.
UNKNOWN = "an unknown agent"
#: Ids that name no agent: stamped when nothing better was known, or a placeholder a caller passed on.
_NAMELESS = frozenset({"", "unknown", "agent", "an agent", "mcp", "other", "none", "null"})

_CLAUDE_TIERS = ("opus", "sonnet", "haiku", "fable")
_GPT = re.compile(r"^gpt-?(\d+(?:\.\d+)?)")
_O_SERIES = re.compile(r"^(o\d)(?:$|[-_])")
_GEMINI = re.compile(r"^gemini-?(\d+(?:\.\d+)?)?-?(pro|flash|ultra|nano)?")


def model_short(model: str | None) -> str | None:
    """A model id in the few words a person uses for it: ``claude-opus-5-5`` → ``Opus``, ``gpt-5.5-codex`` →
    ``GPT-5.5``, ``o3`` → ``o3``, ``gemini-2.5-pro`` → ``Gemini 2.5 Pro``. An id of another line reads as its own bare
    id (``kimi-k3``); ``None`` for nothing."""
    bare = str(model or "").strip().split("/")[-1].lower()
    if not bare:
        return None
    words = re.findall(r"[a-z]+", bare)
    tier = next((t for t in _CLAUDE_TIERS if t in words), None)
    if tier:
        return tier.capitalize()
    if m := _GPT.match(bare):
        return f"GPT-{m.group(1)}"
    if m := _O_SERIES.match(bare):
        return m.group(1)
    if (m := _GEMINI.match(bare)) and (m.group(1) or m.group(2)):
        return " ".join(p for p in ("Gemini", m.group(1), (m.group(2) or "").capitalize()) if p)
    return bare


def label(harness: str | None) -> str | None:
    """The harness's own name (``claude-code`` → ``Claude Code``), its id when the map does not list it, or ``None``
    when the id names no agent."""
    from api.services.source_overview import HARNESS_LABELS

    h = str(harness or "").strip()
    if h.lower() in _NAMELESS:
        return None
    if h.lower() in ("cicada", "sleep"):
        return "Cicada"   # Cicada's own agent stays Cicada
    if h in HARNESS_LABELS:
        return HARNESS_LABELS[h]
    from api.remote.catalog import APPS   # a remote connector's app id (`claude`, `gemini`)

    app = APPS.get(h)
    if app is not None and h != "other":
        return app.label
    if _sleep_model(h):
        return "Cicada"   # a Sleep model's own citation or write: Cicada's work, never named by its model (rail)
    return h


def _sleep_model(h: str) -> bool:
    """A model id where a harness was expected (``gpt-5.4-mini``, ``claude-haiku-4-5``): what Sleep's engine stamps."""
    from api.services import model_catalogue

    return bool(re.search(r"\d", h)) and model_catalogue.family(h) in ("claude", "gpt", "gemini", "grok")


def name(harness: str | None, model: str | None = None) -> str:
    """``Claude Code (Opus)``, ``Codex``, ``ChatGPT``… or :data:`UNKNOWN`. A model rides only beside a named harness: an
    unknown harness with a known model is still an unknown agent, since the model does not say where it ran."""
    lab = label(harness)
    if lab is None:
        return UNKNOWN
    short = model_short(model)
    if short and short.lower().startswith(lab.split()[0].lower() + " "):
        short = short[len(lab.split()[0]) + 1:]   # Gemini (2.5 Pro), not Gemini (Gemini 2.5 Pro)
    return f"{lab} ({short})" if short and short.lower() not in lab.lower() else lab


def known(harness: str | None) -> bool:
    return label(harness) is not None


def cap(text: str) -> str:
    """Sentence start: ``an unknown agent`` → ``An unknown agent``; a name keeps its own case (``claude.ai``)."""
    return text[:1].upper() + text[1:] if text.startswith("an ") else text


def possessive(text: str) -> str:
    """``Claude Code's``, ``an unknown agent's``."""
    return f"{text}'" if text.endswith("s") and not text.endswith(")") else f"{text}'s"


def last_model(fm: dict | None) -> str | None:
    """The last agent turn's model id, from the episode's ``turns`` stamps (``agent_turns``), else its own ``model``
    key (a relayed turn or an API agent's write may stamp one)."""
    from api.services import agent_turns

    found = next((s.model for s in reversed(agent_turns.stamps(fm)) if s.model), None)
    if found:
        return found
    raw = (fm or {}).get("model")
    return agent_turns.clean_model(raw) if isinstance(raw, str) else None


def harness_of(fm: dict | None) -> str | None:
    """The harness or app an episode came from, by its own fields: ``harness``, a relayed app's, an export's app, a
    memory import's provider; ``None`` when they name none."""
    from api.services import episode_actor

    fm = fm if isinstance(fm, dict) else {}
    h = str(fm.get("harness") or "").strip()
    if h and h.lower() not in _NAMELESS:
        return h
    relay = fm.get("relay")
    if isinstance(relay, dict) and str(relay.get("app") or "").strip():
        return str(relay["app"]).strip()
    origin = str(fm.get("origin") or "").strip()
    if origin in episode_actor.EXPORT_APPS:
        return episode_actor.EXPORT_APPS[origin]
    if str(fm.get("source") or "") == "memory_import":
        from api.services import memory_import

        app = memory_import.provider(str(fm.get(memory_import.PROVIDER_KEY) or ""))
        return app.name if app and app.id != "other" else None
    return None


def of_episode(fm: dict | None) -> str:
    """The agent an episode came from, by name with its model when the record holds one, else :data:`UNKNOWN`."""
    return name(harness_of(fm), last_model(fm))


def for_episode(memory_path: Path, episode_id: str | None) -> str | None:
    """:func:`of_episode` of one stored episode; ``None`` for a missing or unreadable one (the caller keeps its own
    words then)."""
    from api.services import bank_index, episode_ids

    if not episode_ids.EPISODE_ID_RE.match(str(episode_id or "")):
        return None
    try:
        f = bank_index.file(memory_path, "episodes", f"{episode_id}.md")
    except Exception:  # noqa: BLE001 — a derived name never fails a read
        return None
    return of_episode(f.frontmatter) if f is not None else None
