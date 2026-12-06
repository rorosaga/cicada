"""A person written with a word in front of their name is read as that name, on a model's word (G148, 2026-12-06).

Stage 1 is asked to write a second person of a first name as "<Name> (what tells them apart)" (#846). For a relative,
a title or a role it writes the word in front instead: "Aunt Sara", "Tía Rosa", "Dr. Kim", "Coach Teo" (in 130 of the
130 such mentions of the stored benchmark extractions). A two-word name is never a mention of the bare name for the
same-name step (`same_name_people.is_bare`), so the aunt and every later "Sara" that is the aunt became two people:
one person cut in two, and a "same as?" question.

Twice a rule without a model read it from letter case, and twice an independent review broke real two-word names with
it: a first name typed in lower case ("met lena Brandt today") is the same shape as "my aunt Sara", in any language, and
no list of words may decide (#871). So here the code only finds the shape and the model reads it:

* **The shape (code):** a person Stage 1 wrote as exactly two words, the second a bare name; the two words are found,
  together, in one of the person's **own** turns (`kind: user`, never an agent's or another speaker's line); neither the
  written name nor its first word is a name already on record or in the batch (a known first name in front is a full
  name, ruling 74b's, never this); the rewritten name passes the same-name step's own exclusions.
* **The read (model, twice):** is the first word part of the name, or a word in front of it (a relation, a title, a
  role)? The small model answers plainly; the main model reads what it called a title again, told to answer "name"
  whenever the word could be part of a name (the small model alone read "my mechanic earl Johnson" as a title in 3 of 5).
  Both must say "title" and copy words the code then finds in that turn, holding both words. Anything else, an unreadable
  answer or a failed call included, leaves the name as Stage 1 wrote it: the old behaviour, a cut at worst, never a join.
* **The rewrite:** "Aunt Sara" becomes "Sara (Aunt)", the qualified form #846 asks Stage 1 for, the written name kept as an
  alias; its edges and values follow. The same-name step then places it like any qualified mention.
* **Never placed without a verdict:** a rewritten mention that the same-name step does not place by a judge's verdict or
  by the record (a name over the batch's cap, a cancelled run, a name the step skips, a thin description) is put back as
  Stage 1 wrote it (`revert`), never sent to the bare name's person by default.

Bound: at most :data:`MAX_CANDIDATES` names a batch, in one call of the small model and, on what it called a title, one of
the main model. Logs counts only.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Awaitable, Callable, Iterable

from loguru import logger

#: Two-word names read in one batch; the rest are left as written.
MAX_CANDIDATES = 24
#: Characters of the person's turn shown around the two words.
WINDOW = 400
#: The mark a rewritten entity carries: the name as Stage 1 wrote it.
MARK = "_titled_from"

SYSTEM = ("You read how a person wrote someone's name in their own message, and say whether the first word is part of "
          "the name. You answer in JSON.")

_ASK = """Each item below is someone the speaker wrote with two words, and the speaker's own message where they wrote it.
For each item, say what the FIRST of the two words is:
- "title": a word in front of the name that is not part of it: what that person is to the speaker or to others (a \
relative, such as an aunt, a cousin, a grandmother, in any language), a title (a doctor, a professor), or a role or \
label (a coach, a neighbour, a boss). The person's name is then the second word alone.
- "name": part of the person's name: a first name, a middle name, a surname, a family name written first, a nickname. \
It is still a name when it is typed in lower case or is also an ordinary word.
- "unsure": the message does not show which.
{extra}For each item copy the shortest words of the message that show it, both words included, exactly as written.

Answer only with JSON: {{"items": [{{"n": <item number>, "first_word": "title" | "name" | "unsure", "quote": "<copied words>"}}]}}

{items}"""

_SKEPTIC = ("Be careful: people type names in lower case and many names are also ordinary words. If the first word could "
            "be part of the person's name here, answer \"name\". Answer \"title\" only when the message plainly shows it "
            "is a word in front of the name.\n")


@dataclass
class Candidate:
    episode: str
    entity: dict
    extraction: dict
    front: str      # the first word as Stage 1 wrote it ("Aunt", "Dr.")
    stem: str       # the second, the name ("Sara")
    turn: str       # the person's own turn that holds both words, folded (`_fold`): where quotes are found
    at: int         # where the two words start in it
    text: str = ""  # the same turn as written: what the model is shown


def _fold(text: str) -> str:
    """Lower case, accents off, one space for any run of whitespace: how a written name is found in a turn, never fuzzy."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).lower().split())


def _phrase(front: str, stem: str) -> re.Pattern:
    """The two words together, as whole words: a full stop after the first is optional ("Dr Kim", "Dr. Kim"), one comma
    may stand between ("my aunt, Sara")."""
    f = re.escape(_fold(front).rstrip("."))
    return re.compile(rf"(?<!\w){f}\.?,?\s{re.escape(_fold(stem))}(?!\w)")


def _two_words(name: str) -> tuple[str, str] | None:
    from api.services import same_name_people

    words = str(name or "").split()
    if len(words) != 2 or re.search(r"[\d@/:()\[\]]", name):
        return None
    front, stem = words
    if not same_name_people.is_bare(stem) or not re.fullmatch(r"[^\W\d_]+\.?", front) or len(front.rstrip(".")) < 2:
        return None
    return front, stem


def qualified(front: str, stem: str) -> str:
    return f"{stem} ({front})"


def candidates(extracted: Iterable[dict], known: set[str], turns_of: Callable[[str], list[str]],
               allowed: Callable[[str, dict], bool] = lambda _n, _e: True) -> list[Candidate]:
    """The persons of a batch that have the shape (module doc). ``known``: every name on record and in the batch, lower
    case (titles, aliases, held lines). ``turns_of``: the person's own turns of a conversation."""
    from api.services import same_name_people

    batch_names = {str(e.get("name") or "").strip().lower() for x in extracted for e in x.get("entities") or []
                   if isinstance(e, dict) and same_name_people.is_bare(str(e.get("name") or ""))}
    names = {k for k in known if k} | batch_names
    found: list[Candidate] = []
    seen: set[tuple[str, str]] = set()
    for extraction in extracted:
        episode = str(extraction.get("episode_id") or "")
        for entity in extraction.get("entities") or []:
            if not isinstance(entity, dict) or str(entity.get("type") or "").lower() != "person" or entity.get(MARK):
                continue
            name = str(entity.get("name") or "").strip()
            pair = _two_words(name)
            if pair is None or not episode or (episode, name.lower()) in seen:
                continue
            front, stem = pair
            if name.lower() in names or front.lower() in names or front.rstrip(".").lower() in names:
                continue    # a name on record is never rewritten; a known first name in front is a full name (74b)
            if not allowed(qualified(front, stem), entity):
                continue
            pattern = _phrase(front, stem)
            hit = next(((t, m.start()) for t in turns_of(episode) for m in [pattern.search(_fold(t))] if m), None)
            if hit is None:
                continue    # the two words are not the person's own, together: left as written
            seen.add((episode, name.lower()))
            found.append(Candidate(episode, entity, extraction, front, stem, _fold(hit[0]), hit[1], str(hit[0])))
            if len(found) >= MAX_CANDIDATES:
                return found
    return found


def _shown(c: Candidate) -> str:
    """The turn as the person wrote it (case and accents are part of what the model reads), cut to :data:`WINDOW`
    characters around the two words; the place is found in the folded turn, so it is near, not exact."""
    text = " ".join((c.text or c.turn).split())
    if len(text) <= WINDOW:
        return text
    centre = round(c.at * len(text) / max(1, len(c.turn)))
    start = max(0, min(centre - WINDOW // 2, len(text) - WINDOW))
    return ("…" if start else "") + text[start:start + WINDOW] + ("…" if start + WINDOW < len(text) else "")


def build_prompt(cands: list[Candidate], *, skeptic: bool = False) -> str:
    items = "\n\n".join(f'{i}. Written: "{c.front} {c.stem}"\n   Message: "{_shown(c)}"' for i, c in enumerate(cands, 1))
    return _ASK.format(extra=_SKEPTIC if skeptic else "", items=items)


def verdicts(parsed: object, cands: list[Candidate]) -> set[int]:
    """The items (0-based) read as "title" with copied words the code finds in that turn, holding both words."""
    out: set[int] = set()
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        return out
    for item in parsed["items"]:
        if not isinstance(item, dict) or str(item.get("first_word") or "").strip().lower() != "title":
            continue
        try:
            i = int(item.get("n")) - 1
        except (TypeError, ValueError):
            continue
        if not 0 <= i < len(cands):
            continue
        c, quote = cands[i], _fold(item.get("quote"))
        if quote and quote in c.turn and _phrase(c.front, c.stem).search(quote):
            out.add(i)
    return out


async def read(cands: list[Candidate], ask: Callable[[str, str], Awaitable[object]],
               strong: Callable[[str, str], Awaitable[object]] | None = None) -> list[Candidate]:
    """The candidates both reads call a word in front of the name: the small model's plain read, then the main model's
    (``strong``; the small one again without it), told to answer "name" whenever it could be one, on what the first
    called a title. A read that fails is no verdict."""
    if not cands:
        return []
    agreed: set[int] | None = None
    for skeptic in (False, True):
        shown = cands if agreed is None else [cands[i] for i in sorted(agreed)]
        try:
            parsed = await ((strong or ask) if skeptic else ask)(SYSTEM, build_prompt(shown, skeptic=skeptic))
        except Exception as exc:  # noqa: BLE001 - a failed read leaves every name as written
            logger.warning(f"Stage 2: the word-in-front read failed ({type(exc).__name__}); names left as written")
            return []
        found = verdicts(parsed, shown)
        agreed = found if agreed is None else {sorted(agreed)[i] for i in found}
        if not agreed:
            return []
    return [cands[i] for i in sorted(agreed or ())]


def rewrite(c: Candidate) -> str:
    """``Aunt Sara`` → ``Sara (Aunt)`` in the extraction, the written name kept as an alias, its edges and values following.
    Returns the new name."""
    written = str(c.entity["name"]).strip()
    new = qualified(c.front, c.stem)
    _rename(c.extraction, written, new)
    c.entity["name"] = new
    c.entity["aliases"] = [*(a for a in c.entity.get("aliases") or [] if str(a).strip().lower() != written.lower()), written]
    c.entity[MARK] = written
    return new


def revert(entity: dict, extraction: dict) -> None:
    """Put a rewritten mention back as Stage 1 wrote it (it was not placed on a verdict)."""
    written = entity.pop(MARK, None)
    if not written:
        return
    new = str(entity.get("name") or "")
    _rename(extraction, new, written)
    entity["name"] = written
    entity["aliases"] = [a for a in entity.get("aliases") or [] if str(a).strip().lower() != written.lower()]


def _rename(extraction: dict, old: str, new: str) -> None:
    low = old.strip().lower()
    for rel in extraction.get("relationships") or []:
        if isinstance(rel, dict):
            for end in ("source", "target"):
                if str(rel.get(end) or "").strip().lower() == low:
                    rel[end] = new
    for value in extraction.get("values") or []:
        if isinstance(value, dict) and str(value.get("entity") or "").strip().lower() == low:
            value["entity"] = new


async def apply(extracted: list[dict], known: set[str], turns_of: Callable[[str], list[str]],
                ask: Callable[[str, str], Awaitable[object]],
                strong: Callable[[str, str], Awaitable[object]] | None = None,
                allowed: Callable[[str, dict], bool] = lambda _n, _e: True) -> list[tuple[dict, dict]]:
    """Find, read and rewrite. Returns ``(entity, extraction)`` of every rewrite, for `revert`."""
    cands = candidates(extracted, known, turns_of, allowed)
    titled = await read(cands, ask, strong)
    for c in titled:
        rewrite(c)
    if cands:
        logger.info(f"Stage 2: {len(cands)} two-word person name(s) read for a word in front, {len(titled)} rewritten "
                    "as the name with a qualifier")   # counts only, never a name
    return [(c.entity, c.extraction) for c in titled]
