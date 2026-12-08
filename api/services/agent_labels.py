"""G264: an agent's own label is never a page (rail: "an agent's words are never the person's"; Stage 1 types).

A captured agent session carries names that belong to the agents, not to the person's world: the session's own name
(Claude Code's ``-n`` / ``/rename``), a team worker's window name, an orchestrator's or main session's role. Sleep's
Stage 1 read them as entities: a worker named for its task became a ``tool``, a ``concept`` or even a ``person`` page.
The windowed read happened to drop most of them; a whole-session read still made them.

This module finds those labels with no model and takes them back out of what Stage 1 answered, beside the engine's own
identity (``engine_identity.scrub_extraction``):

* :func:`of_text`: labels a session's own words give in an agent tool's syntax (``-n <label>``, ``rex window new
  <label>``, ``team-tell <project> orchestrator <label>``, ``briefs/<label>-0215.md``, "You are worker <label>");
* :func:`bank_labels`: every captured session's own name (``session_name``, written at capture), bank wide, cached
  until the episodes folder changes (``bank_index.derived_over``);
* :func:`scrub`: drops an entity named for a label, a label alias, and a relationship or value about one.

Only an agent session (an episode with a ``harness``) is scrubbed: a label means nothing in a chat or a meeting. A
label that is the name of a live page the bank already holds is kept (the thing is in the person's world; a worker
named after it does not erase it), and so is the owner's own name; once a label's own page is archived it no longer
shields itself. Anything else the person really talks about under
a label's name still reaches a page from their other conversations under the normal 2+ rule.
"""

from __future__ import annotations

import re
from pathlib import Path

#: A label: an identifier-like word, as a window or a session is named. Never a flag, a placeholder or a path.
_NAME = r"`?['\"]?(?P<name>[A-Za-z0-9][A-Za-z0-9_.\-]{1,62})['\"]?`?"

#: The syntax that names an agent, in a session's own words (its prompts, its replies, the commands it quotes).
_PATTERNS = [
    # A harness started with a name: `claude -n <label>`, `claude --name <label>`, `codex ... --name <label>`.
    re.compile(r"\b(?:claude|codex)\b[^\n|;&`]{0,400}?\s(?:-n|--name)\s+" + _NAME),
    # A terminal window or session made for an agent: Rex, tmux, herdr.
    re.compile(r"\brex\s+(?:window\s+new|new)\s+" + _NAME),
    re.compile(r"\s--window\s+" + _NAME),
    re.compile(r"\btmux\s+new-(?:window|session)\b[^\n]{0,200}?\s-[ns]\s+" + _NAME),
    re.compile(r"\bherdr\s+agent\s+(?:prompt|new|start)\s+" + _NAME),
    # A message between team layers names its sender: `team-tell <project> orchestrator <label> "..."`.
    re.compile(r"\bteam-tell\s+\S+\s+(?:main|orchestrator)\s+" + _NAME),
    re.compile(r"\btell-(?:orchestrator|main|coordinator)\s+" + _NAME),
    # A worker's brief and handoff are named for it.
    re.compile(r"\bbriefs/" + r"(?P<name>[A-Za-z0-9][A-Za-z0-9_.]*(?:-[A-Za-z][A-Za-z0-9_.]*)*)(?:-\d{4})?\.md"),
    re.compile(r"\bhandoff-(?P<name>[A-Za-z0-9][A-Za-z0-9_]*(?:-[A-Za-z][A-Za-z0-9_]*)*)\.md"),
    # "You are worker <label> of the ... team", "worker `<label>`".
    re.compile(r"\b(?:You are|I am|I'm)\s+(?:the\s+)?worker\s+" + _NAME, re.IGNORECASE),
    re.compile(r"\bworker\s+`(?P<name>[A-Za-z0-9][A-Za-z0-9_.\-]{1,62})`"),
    # "You are <label>." (a name with a `_`, as no sentence word has) and a terminal's "tab `<label>`".
    re.compile(r"\bYou are\s+`?(?P<name>[A-Za-z][A-Za-z0-9\-]*(?:_[A-Za-z0-9\-]+)+)`?[.,:;]"),
    re.compile(r"\b(?:tab|window|pane)\s+`(?P<name>[A-Za-z][A-Za-z0-9]*(?:[_\-][A-Za-z0-9]+)+)`"),
]

#: A role in an agent team is a label too, once the session shows team syntax.
_ROLE_SYNTAX = re.compile(r"\b(?:team-tell\s+\S+\s+|tell-)(?P<name>main|orchestrator|coordinator)\b")

#: Words a model adds to a label's name when it makes a page of it ("<label> worker", "the coordinator session").
_ROLE_WORDS = {"worker", "session", "agent", "window", "pane", "tab", "role", "team"}

#: Page types a label never removes: a thing the person named that a worker was named after.
_KEPT_TYPES = {"project", "organization"}


def norm(name) -> str:
    """A name as compared: lower case, ``_``/``-``/``.``/spaces folded to one space, quotes and backticks gone."""
    s = re.sub(r"[`'\"]", "", str(name or "")).strip().lower()
    return re.sub(r"[\s_.\-]+", " ", s).strip()


def _bare(name) -> str:
    """:func:`norm` without a leading "the" or a trailing role word ("graph bubbles worker" is the label)."""
    words = norm(name).split()
    if words and words[0] == "the":
        words = words[1:]
    while len(words) > 1 and words[-1] in _ROLE_WORDS:
        words = words[:-1]
    return " ".join(words)


def _usable(name: str) -> bool:
    n = norm(name)
    return len(n.replace(" ", "")) >= 3 and not n.isdigit()


def of_text(text: str) -> set[str]:
    """The agent labels a session's own words give, normalised (:func:`norm`)."""
    out: set[str] = set()
    if not text:
        return out
    for pattern in _PATTERNS:
        for m in pattern.finditer(text):
            name = m.group("name").rstrip(".-")
            if _usable(name):
                out.add(norm(name))
    for m in _ROLE_SYNTAX.finditer(text):
        out.add(m.group("name").lower())
    return out


def is_agent_session(episode: dict) -> bool:
    """An episode an agent harness wrote (its labels mean something there; nowhere else)."""
    return bool(str(episode.get("harness") or "").strip()) and str(episode.get("harness")).lower() != "unknown"


def own_labels(episode: dict, content: str) -> set[str]:
    """This session's labels: its own name from capture and the ones its words give."""
    out = of_text(content)
    name = episode.get("session_name")
    if isinstance(name, str) and _usable(name):
        out.add(norm(name))
    return out


def _build(episodes, entities) -> tuple[frozenset[str], frozenset[str]]:
    labels = set()
    for f in episodes:
        name = f.frontmatter.get("session_name")
        if isinstance(name, str) and _usable(name):
            labels.add(norm(name))
    kept = set()
    for f in entities:
        fm = f.frontmatter
        if str(fm.get("status") or "active").strip().lower() in ("archived", "dropped"):
            continue
        # A live page's own name: the thing exists in the person's world (a worker named "unity" never takes Unity
        # away). Aliases only for a project or an organisation: a label the model once added as an alias is no name.
        names = [fm.get("name"), fm.get("title")]
        if str(fm.get("type") or "") in _KEPT_TYPES:
            names += list(fm.get("aliases") or [])
        kept |= {norm(n) for n in names if isinstance(n, str) and n}
    return frozenset(labels), frozenset(kept)


def bank_labels(memory_path: Path | str | None) -> tuple[frozenset[str], frozenset[str]]:
    """(every captured session's own name, the names of the bank's live pages and its projects' and organisations'
    aliases), both normalised.
    Cached per bank until its episodes or pages change; empty without a bank."""
    if not memory_path:
        return frozenset(), frozenset()
    from api.services import bank_index

    try:
        return bank_index.derived_over(Path(memory_path), ("episodes", "entities"), "agent_labels", _build)
    except OSError:
        return frozenset(), frozenset()


def labels_for(episode: dict, content: str, *, memory_path=None, batch: set[str] | None = None,
               owner: str | None = None) -> frozenset[str]:
    """The labels to take out of this episode's extraction: none unless it is an agent session; else its own, the
    batch's and the bank's session names, less the names of the bank's live pages and the owner's name."""
    if not is_agent_session(episode):
        return frozenset()
    bank, kept = bank_labels(memory_path)
    labels = own_labels(episode, content) | set(batch or ()) | set(bank)
    labels -= set(kept)
    if owner:
        labels.discard(norm(owner))
    return frozenset(labels)


def _hit(value, labels: frozenset[str]) -> bool:
    return isinstance(value, str) and bool(value) and (norm(value) in labels or _bare(value) in labels)


def scrub(entities: list, relationships: list, values: list, labels: frozenset[str]) -> int:
    """Drop, in place, every entity named for an agent label, every label alias, and every relationship or value
    about one. Returns how many items went; nothing is logged about which (a label may name the person's work)."""
    if not labels:
        return 0
    dropped = 0
    gone: set[str] = set()
    kept_entities = []
    for entity in entities:
        if isinstance(entity, dict) and _hit(entity.get("name"), labels):
            gone.add(norm(entity.get("name")))
            dropped += 1
            continue
        if isinstance(entity, dict) and isinstance(entity.get("aliases"), list):
            aliases = [a for a in entity["aliases"] if not _hit(a, labels)]
            dropped += len(entity["aliases"]) - len(aliases)
            entity["aliases"] = aliases
        kept_entities.append(entity)
    entities[:] = kept_entities

    def about(item) -> bool:
        if not isinstance(item, dict):
            return False
        return any(_hit(item.get(k), labels) or norm(item.get(k)) in gone
                   for k in ("source", "target", "entity") if item.get(k))

    for items in (relationships, values):
        kept = [item for item in items if not about(item)]
        dropped += len(items) - len(kept)
        items[:] = kept
    return dropped
