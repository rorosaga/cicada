"""Which ``user:`` turns of a captured session another agent typed (the rail "an agent's words are never the person's").

A harness records a prompt another agent types into it (a brief sent to a worker's terminal, ``agy -p "…"`` from a
shell) exactly as it records the person typing, so its body line says ``user:``. Read on its own that line was the
person speaking: on 2026-12-13 Sleep settled a question as "You answered this in a conversation" on the words of a brief
that opened "I am Claude, working for <owner>". This module is the one place that says which turns those are; the
answer is stored as offsets in the episode's own metadata (:data:`KEY`), and `authorship.of` hands it to every reader,
so no reader decides again.

Two signals, neither of them a model, both taken at capture (:func:`at_capture`):

* **the harness says so**: a turn another session of it sent (Claude Code's ``turnOrigin: peer``);
* **the turn says so**: it introduces an agent, "I am Claude, working for …" (:func:`introduces_an_agent`).

``promptSource: sdk`` is **not** one: an app that hosts the harness (the Claude desktop app) records the person's own
typing that way. A turn with no signal stays the person's: a session is never marked whole, because the person types into
sessions agents run. A session first captured before this has no :data:`KEY` and capture never adds one, so an update
changes nothing already stored. The mark is metadata: the body, ``content_hash`` and ``processed`` stay as they are."""
from __future__ import annotations

import re
from pathlib import Path

#: ``[{offset}]``, ascending: where (in the body) each ``user:`` line another agent typed starts. Under ``offset`` like the
#: other sidecars, so masking a turn or a held-back value moves it with them (`sensitive_flags._shift_offsets`).
KEY = "typed_by_agent"

#: How far into a turn an introduction may stand.
_INTRO_CHARS = 600
_AGENT_NAMES = r"Claude\s+Code|Claude|Codex|ChatGPT|Gemini\s+CLI|Gemini|Antigravity|Cursor"
#: "I am <agent>" opening the turn, then what it is doing or for whom, in the same sentence. Only a brief's own "You are …"
#: may stand before it: any other words there may be the person's, passing on what an agent wrote ("it told me this. I am
#: Claude…"), and doubt leaves the turn theirs. A product somebody uses is not who they are.
_INTRO = re.compile(
    rf"\A\s*(?:(?:you\s+are|eres)\b[^\n]{{0,400}}?[.!?]\s+)?(?:(?:hi|hello|hey|hola)[,!.]?\s+)?(?:I\s+am|I['’]m|soy)\s+(?P<who>{_AGENT_NAMES})\b"
    r"(?:\s*\(an?\s+AI\b|(?:\s*\([^)\n]{0,60}\))?\s*,?\s*(?:and\s+)?(?:I\s+am\s+|I['’]m\s+)?"
    r"(?:working|acting|helping|assisting|writing|speaking|asking|reviewing|running|coordinating|on\s+behalf"
    r"|an?\s+AI\b|the\s+(?:orchestrator|coordinator|main)\b|trabajando|actuando|ayudando))",
    re.IGNORECASE)
_WRAP = re.compile(r"</?pasted_content[^>]*>\n?")
_PASTE = re.compile(r"<pasted_content[^>]*>.*?(?:</pasted_content[^>]*>|\Z)", re.DOTALL)


def introduces_an_agent(text: str, owner: str | None = None) -> bool:
    """Does this turn open by saying an agent wrote it? ``owner``: the person's own name, whose first name may be an
    agent's ("Claude Example"): then a bare "I am Claude" is theirs."""
    text = str(text or "")
    if _PASTE.search(text) and _PASTE.sub("", text).strip():
        return False   # words around a paste are whoever pasted it
    hit = _INTRO.match(_WRAP.sub("", text)[:_INTRO_CHARS])
    if hit is None:
        return False
    first = str(owner or "").split()[:1]
    return not (first and first[0].casefold() == " ".join(hit.group("who").split()).casefold())


def stored(fm: dict | None) -> tuple[int, ...]:
    """The offsets an episode's record holds; anything malformed is no mark."""
    raw = (fm or {}).get(KEY) if isinstance(fm, dict) else None
    if not isinstance(raw, list):
        return ()
    at = (row.get("offset") for row in raw if isinstance(row, dict))
    return tuple(sorted({v for v in at if isinstance(v, int) and not isinstance(v, bool) and v >= 0}))


def rows(offsets) -> list[dict]:
    """The stored shape of :data:`KEY`."""
    return [{"offset": at} for at in sorted(offsets)]


# --------------------------------------------------------------------------- at capture

def at_capture(conv, offsets: list[int], before: dict | None, memory_path: Path | None = None) -> list[int]:
    """What a capture can say of its own turns: a peer's, one that introduces an agent, and whatever an earlier pass
    found in this session (``before``: the stored record). A kept turn's offset never moves until the session cap drops
    a middle, so what lies past that point is left for the next pass to find again."""
    until = offsets[conv.gap.after] if conv.gap is not None and conv.gap.after < len(offsets) else None
    known = {at for at in stored(before) if until is None or at < until}
    said = {i for i, turn in enumerate(conv.turns) if turn.role == "user" and introduces_an_agent(turn.text)}
    if said and memory_path is not None:   # the owner's page is read only when some turn introduces anybody
        from api.services import owner_identity

        owner = owner_identity.owner_name(memory_path)
        said = {i for i in said if introduces_an_agent(conv.turns[i].text, owner)}
    return [at for i, (at, turn) in enumerate(zip(offsets, conv.turns))
            if turn.role == "user" and (turn.origin == "peer" or at in known or i in said)]
