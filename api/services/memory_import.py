"""Bring the memory another AI app holds into Cicada, one provider at a time (owner 2026-12-01).

The person copies a prompt tuned to one provider's memory into a chat with that provider, pastes the answer back, sees
what it holds, and adds it. Three steps, no file, no export to wait for (ruling 58: one-time, nothing reminds them).

What each provider keeps differs, so each gets its own prompt (`PROVIDERS`):

- **Claude** keeps memory as files — a profile, preferences, and topic files (people, projects, areas) — plus each
  project's own memory. Its prompt asks for every file as its own section, in the file's own words.
- **ChatGPT** keeps saved memories, a memory summary ("a brief overview… not a complete list") and custom
  instructions. Its prompt asks for every saved memory word for word, then the summary and the instructions.
- **Gemini** keeps saved info (Personal context) and its own instructions.
- **Everyone else** (Perplexity, Grok, Copilot, Meta AI, anything) gets the generic prompt.

Every prompt asks for the same parseable answer (:data:`FORMAT`): one code block, ``## <kind>: <title>`` sections, one
fact per ``- [stated|inferred] text (date)`` line, nothing invented. :func:`parse` reads it with no model — a
paste that ignored the format still reads, line by line, as unmarked facts.

**No model at capture.** The answer becomes ONE episode (``source: memory_import``, ``origin: ai-memory``) through
`episode_staging`, like a chat export's memory entry (``claude_memory``): the provider's words, never the person's
(``evidence_kind: assistant``), untimed (`episode_time.UNTIMED_SOURCES` — a summary is no mention and moves no decay
clock), and Sleep reads it with a note that it is a lower-trust summary whose ``[inferred]`` lines are guesses
(`entity_extractor.MEMORY_IMPORT_NOTE`). Facts an earlier import already brought are left out (their hashes ride in the
episode's frontmatter, :data:`ITEMS_KEY`); a section naming a page the bank already holds is shown as known, never
merged here — Sleep's resolver joins it. :func:`undo` tombstones the import: unread, it is never read; read, ruling 75
keeps what it taught, marked.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from api.services import episode_ids as ids, episode_staging, id_utils, markdown_parser, private_store

SOURCE = "memory_import"
ORIGIN = "ai-memory"
#: Frontmatter: the provider id, and the hashes of the facts this import added (the next import's dedup).
PROVIDER_KEY = "memory_provider"
ITEMS_KEY = "memory_items"
SOURCE_ID_PREFIX = "memory-import:"

MAX_CHARS = 200_000
MAX_ITEMS = 2_000
MAX_ITEM_CHARS = 2_000

#: Section kinds a prompt asks for; any other word reads as a topic.
KINDS = ("profile", "preferences", "instructions", "person", "project", "topic", "summary")
_KIND_ALIASES = {
    "people": "person", "persons": "person", "projects": "project", "topics": "topic", "area": "topic",
    "areas": "topic", "preference": "preferences", "instruction": "instructions", "custom instructions": "instructions",
    "you": "profile", "about me": "profile", "saved": "topic", "saved memories": "topic", "saved info": "topic",
    "memory": "topic", "memories": "topic", "file": "topic",
}
BASES = ("stated", "inferred", "unmarked")
_BASIS_ALIASES = {"stated": "stated", "said": "stated", "user": "stated", "told": "stated",
                  "inferred": "inferred", "guess": "inferred", "guessed": "inferred", "assistant": "inferred",
                  "assumed": "inferred"}


# --- The prompts ----------------------------------------------------------------------------------------------------

FORMAT = """\
Answer with ONE code block and nothing outside it. Inside the code block use exactly this format:

## <kind>: <title>
- [stated] <one fact> (<date>)
- [inferred] <one fact> (<date>)

Rules:
- <kind> is one of: profile, preferences, instructions, person, project, topic.
- Title a person or project section with its name alone; how they relate to me is a fact inside it.
- [stated] means I told you this myself. [inferred] means you concluded it from our conversations.
- (<date>) is when you learned it or when it was true, as YYYY-MM-DD, YYYY-MM or YYYY. Leave it out if you don't know.
- One fact per line. Use the exact wording you have stored wherever you can.
- Never invent, complete or guess anything that is not already in your memory. Leave out any section you have \
nothing for.
- Do not summarize, merge or skip entries. If your answer has to stop before everything is listed, end with the \
line: ## more: not finished"""

_OPENING = "I'm moving my memory to another app I use. "


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    #: Where a new chat starts (the "Open" step). ``None``: the person opens it themselves.
    chat_url: str | None
    #: Where the person can see what this provider remembers, when it has such a page.
    memory_url: str | None
    #: The words before :data:`FORMAT`, tuned to what this provider keeps.
    ask: str

    @property
    def prompt(self) -> str:
        return f"{_OPENING}{self.ask}\n\n{FORMAT}"


_CLAUDE = (
    "List everything in your memory about me. You keep it as memory files: my profile, my preferences, and topic "
    "files such as career, interests, places, past projects and the people in my life. Output every memory file "
    "you can see as its own section, titled with the file's own name, and copy each file's content as close to "
    "word for word as you can. Give each person, each project and each area its own section (kind person, project "
    "or topic). Include the memory of this project too, if this chat is in one."
)
_CHATGPT = (
    "List every saved memory you have about me, word for word, each as its own line. Then add what your memory "
    "summary and my past chats tell you about me that is not already listed, and my custom instructions (what I "
    "asked you to know about me and how I want you to respond) under kind instructions. Give each person and each "
    "project its own section (kind person or project)."
)
_GEMINI = (
    "List everything you know about me from my saved info (personal context) and from our past chats, and my "
    "instructions for you (under kind instructions). Copy saved info word for word, each item as its own line. "
    "Give each person and each project its own section (kind person or project)."
)
_GENERIC = (
    "List every memory you have stored about me and anything you have learned about me from our past "
    "conversations, and any instructions I gave you about how to respond (under kind instructions). Give each "
    "person and each project its own section (kind person or project)."
)

PROVIDERS: dict[str, Provider] = {p.id: p for p in (
    Provider("claude", "Claude", "https://claude.ai/new", "https://claude.ai/settings", _CLAUDE),
    Provider("chatgpt", "ChatGPT", "https://chatgpt.com/", "https://chatgpt.com/#settings/Personalization", _CHATGPT),
    Provider("gemini", "Gemini", "https://gemini.google.com/app", "https://gemini.google.com/saved-info", _GEMINI),
    Provider("perplexity", "Perplexity", "https://www.perplexity.ai/", None, _GENERIC),
    Provider("grok", "Grok", "https://grok.com/", None, _GENERIC),
    Provider("copilot", "Copilot", "https://copilot.microsoft.com/", None, _GENERIC),
    Provider("meta", "Meta AI", "https://www.meta.ai/", None, _GENERIC),
    Provider("other", "Another app", None, None, _GENERIC),
)}


def provider(provider_id: str) -> Provider | None:
    return PROVIDERS.get(str(provider_id or "").strip().lower())


# --- Reading the answer ---------------------------------------------------------------------------------------------

@dataclass
class Item:
    text: str
    basis: str = "unmarked"
    date: str | None = None
    #: The end of a stated range, "(2025-12 to 2026-03)" (Gemini's habit; owner 2026-12-03), or ``present``.
    until: str | None = None
    #: An earlier import already brought this fact (:data:`ITEMS_KEY`); it is left out of the episode.
    known: bool = False
    #: The same fact stood earlier in this answer: left out like a known one, but never "already in your memory"
    #: (the 2026-12-03 rehearsal showed "4 already in your memory" on an empty memory).
    repeated: bool = False

    @property
    def key(self) -> str:
        return item_key(self.text)


@dataclass
class Section:
    kind: str
    title: str
    items: list[Item] = field(default_factory=list)
    #: The page the bank already holds under this exact name (a person's or a project's), else ``None``.
    page: str | None = None


@dataclass
class Parsed:
    sections: list[Section]
    #: The answer ends with the prompt's ``## more: not finished``: the provider stopped before the end.
    truncated: bool = False
    #: Lines the answer held past :data:`MAX_ITEMS`, left out.
    dropped: int = 0

    @property
    def items(self) -> list[Item]:
        return [i for s in self.sections for i in s.items]


_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADER = re.compile(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$")
_BOLD_HEADER = re.compile(r"^\s*\*\*(.+?)\*\*\s*:?\s*$")
_BULLET = re.compile(r"^\s*(?:[-*•–]|\d{1,3}[.)])\s+(.*)$")
_BASIS = re.compile(r"^\[\s*([A-Za-z ]+?)\s*\]\s*:?\s*")
_DAY = r"\d{4}(?:-\d{2}(?:-\d{2})?)?"
#: A trailing date, or a range of two ("(2025-12 to 2026-03)", "(2024 – present)"): the start is the item's date.
_DATE = re.compile(
    r"\s*[(\[]\s*(?:date\s*:?\s*|saved\s*:?\s*|as of\s+)?(" + _DAY + r")"
    r"(?:(?:\s*(?:to|until|through|\u2013|\u2014)\s*|\s+-\s+)(" + _DAY + r"|present|now|today))?\s*[)\]]\s*\.?\s*$",
    re.IGNORECASE)
_LEAD_DATE = re.compile(r"^\[?(\d{4}-\d{2}(?:-\d{2})?)\]?\s*[-–:]\s+")
_MORE = re.compile(r"^\s*#{1,6}\s*more\s*:", re.IGNORECASE)


def _kind_and_title(header: str) -> tuple[str, str]:
    head, sep, rest = header.partition(":")
    word = head.strip().lower()
    if sep and rest.strip():
        if word in KINDS:
            return word, rest.strip()
        if word in _KIND_ALIASES:
            return _KIND_ALIASES[word], rest.strip()
    word = header.strip().lower()
    if word in KINDS:
        return word, header.strip().title()
    return _KIND_ALIASES.get(word, "topic"), header.strip()


def _item(line: str) -> Item | None:
    text = line.strip()
    basis = "unmarked"
    m = _BASIS.match(text)
    if m and m.group(1).strip().lower() in _BASIS_ALIASES:
        basis = _BASIS_ALIASES[m.group(1).strip().lower()]
        text = text[m.end():]
    date = until = None
    d = _DATE.search(text)
    if d:
        date, until, text = d.group(1), (d.group(2) or "").lower() or None, text[:d.start()]
    else:
        lead = _LEAD_DATE.match(text)
        if lead:
            date, text = lead.group(1), text[lead.end():]
    text = text.strip().rstrip(";").strip()
    if not text:
        return None
    return Item(text=text[:MAX_ITEM_CHARS], basis=basis, date=date, until=until)


def _inside_fences(lines: list[str]) -> list[str]:
    """The lines inside the answer's code blocks when it has any (the chat's own words around the block — "Here is
    everything:" — are no memory), else every line. A block left open runs to the end."""
    if not any(_FENCE.match(line) for line in lines):
        return lines
    out: list[str] = []
    inside = False
    for line in lines:
        if _FENCE.match(line):
            inside = not inside
        elif inside:
            out.append(line)
    return out


def parse(answer: str) -> Parsed:
    """The provider's answer as sections of facts. Lenient by design: only the code blocks are read when there are any, a bullet with no
    ``[stated]``/``[inferred]`` mark is ``unmarked``, a plain line under a section is a fact too, and text before the
    first header is a ``summary`` section. Never raises on any text."""
    sections: list[Section] = []
    current: Section | None = None
    truncated = False
    count = dropped = 0
    for raw in _inside_fences(str(answer or "")[:MAX_CHARS].splitlines()):
        if not raw.strip():
            continue
        if _MORE.match(raw):
            truncated = True
            continue
        header = _HEADER.match(raw) or _BOLD_HEADER.match(raw)
        if header:
            kind, title = _kind_and_title(header.group(1))
            current = Section(kind=kind, title=title[:200])
            sections.append(current)
            continue
        bullet = _BULLET.match(raw)
        item = _item(bullet.group(1) if bullet else raw)
        if item is None:
            continue
        if count >= MAX_ITEMS:
            dropped += 1
            continue
        if current is None:
            current = Section(kind="summary", title="Summary")
            sections.append(current)
        current.items.append(item)
        count += 1
    return Parsed(sections=[s for s in sections if s.items], truncated=truncated, dropped=dropped)


def item_key(text: str) -> str:
    """A fact's identity across imports and providers: case, accents, punctuation and spacing folded — never
    fuzzy (two wordings of one fact are two facts here; Sleep's resolver joins them)."""
    folded = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    folded = " ".join(re.sub(r"[^a-z0-9]+", " ", folded).split())
    return hashlib.sha256(folded.encode()).hexdigest()[:16]


# --- What the bank already holds ------------------------------------------------------------------------------------

def _standing(memory_path: Path) -> list[episode_staging.IndexEntry]:
    """The imports that stand (an undone one is tombstoned and no longer counts), from the stager's one cached read
    of the episodes' frontmatter (`episode_staging.scan`), newest id first."""
    episodes_dir = private_store.folder(memory_path)
    if not episodes_dir.is_dir():
        return []
    index, _ = episode_staging.scan(episodes_dir)
    rows = [e for sid, e in index.items()
            if sid.startswith(SOURCE_ID_PREFIX) and e.fm.get("source") == SOURCE and not e.fm.get("source_deleted_at")]
    return sorted(rows, key=lambda e: e.path.stem, reverse=True)


def known_items(memory_path: Path) -> set[str]:
    """The fact keys every earlier import that still stands added."""
    return {str(k) for e in _standing(memory_path) for k in e.fm.get(ITEMS_KEY) or []}


def mark_known(parsed: Parsed, memory_path: Path) -> Parsed:
    """Mark facts an earlier import brought, and the person and project sections whose exact name a page holds."""
    earlier = known_items(memory_path)
    in_answer: set[str] = set()
    for section in parsed.sections:
        for item in section.items:
            item.repeated = item.key in in_answer   # the same fact twice in one answer is added once
            item.known = item.repeated or item.key in earlier
            in_answer.add(item.key)
    named = [s for s in parsed.sections if s.kind in ("person", "project")]
    names = id_utils.build_name_index(memory_path / "entities") if named else {}
    for section in named:
        key = section.title.strip().lower()
        if key not in names.ambiguous:
            section.page = names.get(key) or names.get(id_utils.sanitize_id(section.title))
    return parsed


@dataclass
class Counts:
    facts: int = 0
    new: int = 0
    known: int = 0
    #: Facts the answer itself repeats, added once; not counted in ``known``.
    repeated: int = 0
    inferred: int = 0
    people: int = 0
    projects: int = 0
    topics: int = 0


def counts(parsed: Parsed) -> Counts:
    out = Counts()
    for section in parsed.sections:
        fresh = [i for i in section.items if not i.known]
        out.facts += len(section.items)
        out.new += len(fresh)
        out.repeated += sum(1 for i in section.items if i.repeated)
        out.known += sum(1 for i in section.items if i.known and not i.repeated)
        out.inferred += sum(1 for i in fresh if i.basis == "inferred")
        if fresh:
            if section.kind == "person":
                out.people += 1
            elif section.kind == "project":
                out.projects += 1
            elif section.kind == "topic":
                out.topics += 1
    return out


# --- Writing it -----------------------------------------------------------------------------------------------------

def render(p: Provider, parsed: Parsed, *, on: str, include_inferred: bool = True) -> tuple[str, list[str]]:
    """The episode body — the new facts in the prompt's own grammar under a one-line header saying whose summary it
    is — and the keys of the facts it holds."""
    lines = [f"{p.name} memory, as {p.name} gave it on {on}. Lines marked [inferred] are {p.name}'s own guesses."]
    keys: list[str] = []
    for section in parsed.sections:
        fresh = [i for i in section.items if not i.known and (include_inferred or i.basis != "inferred")]
        if not fresh:
            continue
        lines += ["", f"## {section.kind}: {section.title}"]
        for item in fresh:
            lines.append(f"- [{item.basis}] {item.text}" + (f" ({item.date}{f' to {item.until}' if item.until else ''})" if item.date else ""))
            keys.append(item.key)
    return "\n".join(lines), keys


@dataclass
class Added:
    episode_id: str | None
    facts: int
    counts: Counts


def draft(p: Provider, parsed: Parsed, *, now: datetime | None = None,
          include_inferred: bool = True) -> tuple[episode_staging.EpisodeDraft | None, list[str]]:
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    body, keys = render(p, parsed, on=ids.id_day(moment), include_inferred=include_inferred)
    if not keys:
        return None, []
    stamp = moment.isoformat().replace("+00:00", "Z")
    # One import is one episode; its id is its content, so the same answer pasted twice is one import.
    sid = f"{SOURCE_ID_PREFIX}{p.id}:{hashlib.sha256(body.encode()).hexdigest()[:16]}"
    return episode_staging.EpisodeDraft(
        title=f"{p.name} memory",
        source_id=sid,
        timestamp=stamp,
        original_date=ids.id_day(moment),
        source=SOURCE,
        origin=ORIGIN,
        body=body,
        writer=ORIGIN,   # its own writer, so its numbers are scrubbed like a chat's (episode_scrub.PHONE_WRITERS)
        extra={"evidence_kind": "assistant", PROVIDER_KEY: p.id, ITEMS_KEY: keys},
    ), keys


def add(memory_path: Path, p: Provider, parsed: Parsed, *, now: datetime | None = None,
        include_inferred: bool = True) -> Added:
    """Stage the import's new facts as one episode, after marking what is already known. Nothing new: no episode."""
    mark_known(parsed, memory_path)
    tally = counts(parsed)
    d, keys = draft(p, parsed, now=now, include_inferred=include_inferred)
    if d is None:
        return Added(None, 0, tally)
    episodes_dir = private_store.folder(memory_path)
    episodes_dir.mkdir(parents=True, exist_ok=True)
    result = episode_staging.stage([d], episodes_dir)
    episode_id = next(iter(result.touched.values()), None) if result.touched else None
    if episode_id is None:
        episode_id = _episode_for(episodes_dir, d.source_id or "")
    return Added(episode_id, len(keys), tally)


def _episode_for(episodes_dir: Path, source_id: str) -> str | None:
    index, _ = episode_staging.scan(episodes_dir)
    entry = index.get(source_id)
    return entry.path.stem if entry else None


def imports(memory_path: Path) -> list[dict]:
    """The imports that stand, newest first: ``{episode_id, provider, facts, at, read}``."""
    return [{"episode_id": e.path.stem, "provider": str(e.fm.get(PROVIDER_KEY) or "other"),
             "facts": len(e.fm.get(ITEMS_KEY) or []), "at": e.fm.get("timestamp"), "read": bool(e.fm.get("processed"))}
            for e in _standing(memory_path)]


def undo(memory_path: Path, episode_id: str) -> str | None:
    """Take an import back: its episode is tombstoned through the stager. Unread, Sleep never reads it; read, what it
    taught stays, marked as from a removed source (ruling 75). Returns ``"unread"``/``"read"``, or ``None`` when the
    id is not a standing import."""
    episodes_dir = private_store.folder(memory_path)
    path = episodes_dir / f"{episode_id}.md"
    if not re.fullmatch(r"ep_[0-9A-Za-z_-]+", episode_id or "") or not path.is_file():
        return None
    fm = markdown_parser.parse(path).frontmatter or {}
    sid = str(fm.get("source_id") or "")
    if fm.get("source") != SOURCE or not sid.startswith(SOURCE_ID_PREFIX) or fm.get("source_deleted_at"):
        return None
    was_read = bool(fm.get("processed"))
    episode_staging.stage([], episodes_dir, deleted_source_ids=[sid])
    return "read" if was_read else "unread"


# --- What a section makes (owner 2026-12-03, D1) --------------------------------------------------------------------

#: A section kind that is enough for a page: a person or a project the other app keeps a section on. The page is quiet
#: (`quiet_pages`: an AI-memory import is an import) until the person mentions it, as an imported book is (ruling 64).
PAGE_KINDS = ("person", "project")
_HEAD_RE = re.compile(r"^## (person|project): (.+?)\s*$", re.M)


def _fold_name(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", folded).split())


def section_heads(body: str) -> dict[str, str]:
    """``{folded title: kind}`` for every person and project section an import's stored body holds."""
    return {_fold_name(m.group(2)): m.group(1) for m in _HEAD_RE.finditer(body or "") if _fold_name(m.group(2))}


def heads_section(memory_path, episode_ids, entity: dict) -> bool:
    """True when one of ``episode_ids`` is an AI-memory import with a person or project section titled with this
    entity's name or one of its aliases (folded; a person's first name alone never counts), of a kind that fits: a
    person section only for a person, a project section for anything else (ruling 56: never a project page)."""
    if memory_path is None:
        return False
    from api.services import bank_index
    kind = str(entity.get("type") or "").lower()
    names = {_fold_name(n) for n in [entity.get("name"), *(entity.get("aliases") or [])] if n}
    names |= {_fold_name(re.sub(r"\s*\([^)]*\)\s*$", "", str(entity.get("name") or "")))}
    names.discard("")
    if not names:
        return False
    for episode_id in sorted({str(e).split("#", 1)[0] for e in episode_ids or () if str(e).startswith("ep_")}):
        entry = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
        if entry is None or entry.frontmatter.get("source") != SOURCE:
            continue
        for title, section_kind in section_heads(entry.body()).items():
            if title in names and (section_kind == "person") == (kind == "person"):
                return True
    return False
