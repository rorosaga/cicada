"""Stage 4 once per run (G237, `run_finish`): the habits a run's conversations show, looked for over all of them together.

After every batch Stage 4 was shown the pages that batch changed, without which conversation said what, nor the habits
already known. One habit seen in two batches was found twice under two names, and one seen once in each of two batches was
found in neither. Here the finishing pass reads the run as a whole:

* **What it reads**: each conversation of the run, dated, with the lines it left on the bank's pages
  (`section_provenance` names the conversation a line came from). About :data:`CALL_CHARS` a call, in the order said, so
  most runs are one call and a long one a few.
* **What it is shown**: the habits already on a page, the ones seen once and held (`skill_hold`), the ones an earlier call
  of this pass found, and the ones the person removed. A habit that is one of those comes back under that very name, so it
  strengthens a page instead of starting a second one.
* **What it must give**: the conversations that show it. Code keeps only conversations it was shown, that also left a line
  on a page the habit names (`skill_grounding.ground`); a new page still needs two (owner ruling 2026-10-09), and one is
  held.

Nothing is written here: the answer goes through `skill_grounding` like any other of Stage 4's.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from api.services import bank_index, engine_errors, entity_body, episode_time, json_parse, section_provenance, skill_hold
from api.services.id_utils import sanitize_id
from api.services.skill_tag import is_agent_skill

#: What one call reads of the run's lines, and what it is shown of the habits already known.
CALL_CHARS = 40000
KNOWN_CHARS = 12000
CONVERSATION_CHARS = 6000
LINE_CHARS = 320
#: The conversations a found habit rests on, for `skill_grounding.ground` (set here, never read off a model's reply).
CITED = "_cited_conversations"

RULES = """You read what a person's conversations left in their memory, conversation by conversation, to find how this person works.

A habit is something an agent could follow next time to work the way this person does: a sequence they keep repeating, or a
choice they keep making.
   Examples: "Checks the open issues before planning the day."
             "Asks for a short summary first and the detail after."
It must be something the person themselves DOES, shown by what they did or asked for on separate occasions. None of these is
a habit: a fact about them (what they know, own, like or use, where they work, who they know); a subject that comes up
often; one project's plan, decision or status; something an assistant or another person did; how their notes or links are
filed; general good practice nobody showed them doing.

You are given the habits already known. When what you see is one of them, even worded differently, narrower or wider, give
its name exactly as listed in "same_as". Never return a second wording of a known habit, and never one listed as removed.

For each habit give the tags of the conversations that show it. Two or more separate ones are needed; give a single one only
when the person says outright that they always do it. Most runs show none or a few: leave out whatever you would have to
argue for.

Output valid JSON:
{
  "skills": [
    {
      "name": "What to do, or how they like it done",
      "same_as": "the known habit's exact name, or null",
      "description": "1-2 sentences written as an instruction or observation",
      "evidence_entities": ["the names in [brackets] on the lines that show it"],
      "conversations": ["C2", "C7"],
      "confidence": 0.7
    }
  ]
}
If there is none, return {"skills": []}."""

INPUT = """HABITS ALREADY KNOWN:
{known}

REMOVED BY THE PERSON (never return these):
{removed}

CONVERSATIONS, in the order they happened, with what each left in their memory:
{conversations}"""


@dataclass
class Found:
    """``skills`` and ``extracted`` for `skill_grounding.ground`; ``unread``: conversations whose call gave no usable reply."""

    skills: list[dict] = field(default_factory=list)
    extracted: list[dict] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    #: Conversations past ``max_calls``, not asked about yet.
    later: list[str] = field(default_factory=list)
    calls: int = 0


@dataclass
class _Conversation:
    id: str
    timestamp: str | None
    untimed: bool
    origin: str
    lines: list[tuple[str, str]] = field(default_factory=list)   # (page name, line)


def _conversations(memory_path: Path, ids: list[str], existing: list[dict]) -> list[_Conversation]:
    """The run's conversations that left something on a page, in the order they were said."""
    from api.services import inbox_tend
    from api.services.sleep_cycle import _derive_origin

    wanted = set(ids)
    out: dict[str, _Conversation] = {}
    for f in bank_index.files(memory_path, "episodes"):
        if f.stem not in wanted:
            continue
        fm = f.frontmatter
        origin = str(fm.get("origin") or _derive_origin(fm.get("source")) or "")
        if inbox_tend.record_origin(origin):
            continue   # a saved item or a calendar entry shows no habit (`skill_grounding`)
        untimed = not episode_time.counts_as_activity(fm)
        out[f.stem] = _Conversation(f.stem, None if untimed else str(fm.get("timestamp") or "") or None, untimed, origin)
    for page in existing:
        fm = page.get("frontmatter") or {}
        if str(fm.get("type") or "") in ("skill", "media") or str(fm.get("status") or "active") in ("dropped", "archived"):
            continue
        sources = [str(e) for e in fm.get("source_episodes") or []]
        if not any(e in out for e in sources):
            continue
        name, body = str(fm.get("name") or page["id"]), page.get("body") or ""
        rows = section_provenance.matched(fm, body)
        for section in ("key_facts", "history"):
            held = rows.get(section) or {}
            for item in section_provenance.scan(body).get(section) or []:
                said_in = [ev.episode for ev in held[item.key][1]] if item.key in held else sources[:1] if len(sources) == 1 else []
                text = " ".join(entity_body._bullet_lines(item.text) or [item.text])[:LINE_CHARS]
                for ep_id in dict.fromkeys(said_in):
                    if ep_id in out:
                        out[ep_id].lines.append((name, text))
    return sorted((c for c in out.values() if c.lines), key=lambda c: (c.timestamp or c.id[3:13], c.id))


def _block(tag: str, convo: _Conversation) -> str:
    rows, room = [], CONVERSATION_CHARS
    for name, text in dict.fromkeys(convo.lines):
        row = f"- [{name}] {text}"
        room -= len(row)
        if room < 0:
            break
        rows.append(row)
    return f"{tag} ({(convo.timestamp or convo.id[3:13])[:10]})\n" + "\n".join(rows)


def _calls(convos: list[_Conversation]) -> list[list[tuple[str, _Conversation, str]]]:
    calls: list[list[tuple[str, _Conversation, str]]] = [[]]
    room = CALL_CHARS
    for n, convo in enumerate(convos, 1):
        block = _block(f"C{n}", convo)
        if len(block) > room and calls[-1]:
            calls.append([])
            room = CALL_CHARS
        calls[-1].append((f"C{n}", convo, block))
        room -= len(block)
    return [c for c in calls if c]


def _known(memory_path: Path, existing: list[dict]) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """``({page id: (name, line)}, removed names)``: every habit on a page, newest first, then the held ones."""
    pages, removed = [], []
    for page in existing:
        fm = page.get("frontmatter") or {}
        if str(fm.get("type") or "") != "skill" or is_agent_skill(fm):
            continue
        name = str(fm.get("name") or page["id"])
        if fm.get("status") == "dropped":
            removed.append(name)
            continue
        summary = entity_body.parse_sections(page.get("body") or "").get("Summary", "").strip()
        pages.append((str(fm.get("last_referenced") or ""), page["id"], name, " ".join(summary.split())))
    known = {pid: (name, text) for _day, pid, name, text in sorted(pages, reverse=True)}
    for line in skill_hold.load(memory_path):
        known.setdefault(line.slug, (line.name, f"(seen once so far) {line.description}"))
    return known, removed


def _known_text(known: dict[str, tuple[str, str]]) -> str:
    """Every name, always; the descriptions while there is room."""
    room = KNOWN_CHARS - sum(len(name) + 3 for name, _ in known.values())
    rows = []
    for name, text in known.values():
        text = text[:240]
        room -= len(text)
        rows.append(f"- {name}: {text}" if text and room > 0 else f"- {name}")
    return "\n".join(rows) or "(none)"


async def find(memory_path: Path, ids: list[str], existing: list[dict], settings, *, max_calls: int | None = None) -> Found:
    """The run's habits. An engine that fails or meets its limit raises, and the conversations stay owed. Past ``max_calls``
    the rest are ``later``: read in a next go, which is shown what this one found."""
    import asyncio

    from api.services.price_supplement import load_litellm
    from api.services.providers import resolve_llm_fn

    memory_path = Path(memory_path)
    convos = await asyncio.to_thread(_conversations, memory_path, ids, existing)
    found = Found(extracted=[{
        "episode_id": c.id, "origin": c.origin,
        "entities": [{"name": name, "untimed": c.untimed, "source_episode_timestamp": c.timestamp}
                     for name in dict.fromkeys(name for name, _ in c.lines)]} for c in convos])
    if len(convos) < 1:
        return found
    known, removed = await asyncio.to_thread(_known, memory_path, existing)
    gone = {sanitize_id(name) for name in removed}
    llm_fn = resolve_llm_fn(settings, model=settings.effective_consolidation_model,
                            completion=load_litellm().acompletion, stage="skills")
    calls = _calls(convos)
    found.later = [c.id for call in calls[max_calls:] for _t, c, _b in call] if max_calls else []
    for call in calls[:max_calls or None]:
        prompt = INPUT.format(known=_known_text(known), removed="\n".join(f"- {n}" for n in removed) or "(none)",
                              conversations="\n\n".join(block for _t, _c, block in call))
        found.calls += 1
        try:
            response = await llm_fn(messages=[{"role": "system", "content": RULES}, {"role": "user", "content": prompt}],
                                    response_format={"type": "json_object"})
            rows = json_parse.parse_json_object(response.choices[0].message.content).get("skills") or []
        except engine_errors.EngineError:
            raise
        except Exception as exc:  # noqa: BLE001 - a reply that cannot be read: these conversations stay owed
            logger.warning(f"Habits: a call gave no usable reply ({type(exc).__name__})")
            found.unread += [c.id for _t, c, _b in call]
            continue
        by_tag = {tag: c.id for tag, c, _b in call}
        for row in rows if isinstance(rows, list) else []:
            skill = _checked(row, by_tag, known, gone)
            if skill is not None:
                found.skills.append(skill)
                known.setdefault(sanitize_id(skill["name"]), (skill["name"], skill["description"]))
    return found


def _checked(row, by_tag: dict[str, str], known: dict[str, tuple[str, str]], gone: set[str]) -> dict | None:
    if not isinstance(row, dict):
        return None
    name, same = str(row.get("name") or "").strip(), str(row.get("same_as") or "").strip()
    by_name = {known_name.casefold(): known_name for known_name, _ in known.values()}
    # The known habit's own name, whether it was given as `same_as` or as the name.
    name = by_name.get(same.casefold()) or by_name.get(name.casefold()) or name
    description = str(row.get("description") or "").strip()
    tags = row.get("conversations")
    cited = [by_tag[t] for t in (str(x).strip().strip("[]") for x in tags) if t in by_tag] if isinstance(tags, list) else []
    if not name or not description or not cited or sanitize_id(name) in gone or sanitize_id(same) in gone:
        return None
    return {"name": name, "description": description, "evidence_entities": row.get("evidence_entities") or [],
            "confidence": row.get("confidence", 0.5), CITED: list(dict.fromkeys(cited))}
