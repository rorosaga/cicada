"""The save sheet's taste chips (2026-12-05, the taste ladder): Feels, Feels like and Ingredients, from his own words.

The owner said yes (5 Dec) to the save-reason report: three optional chip rows under the four reasons. The chips come
from what he already said, **by code, never a model** (the capture rail: no model at the moment of saving):

* the feelings, references and ingredients he picked on earlier saves (``saved_why`` records, every answer);
* phrases parsed from the words he typed in a reason, with fixed patterns: "feels X", "feels like X",
  "X lighting / type / grain / texture / collage …" (:func:`phrases`);
* the move names of the technique files under ``design/techniques/`` when there are any (looks_mechanism's; a name he
  gave there, ``named_by: person``, ranks above a reading's).

Ranked like the Mac's ``SaveWhySuggest.picks``: how often, how recently (a use counts half after
:data:`HALF_LIFE_DAYS`), and each chip carries the sites it was used on so a client can boost the same site. Cold
start: *Feels* falls back on six plain words (:data:`GENERIC_FEELS`); *Feels like* and *Ingredients* stay empty until
he has one of his own, so no row ever shows invented taste. Read-only, cached on the episodes folder's headers.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from api.services import bank_index

#: Feels' cold start: six plain words we wrote, never anyone's taxonomy. Shown after his own, never ranked above one.
GENERIC_FEELS = ("Calm", "Playful", "Uncomfortable", "Nostalgic", "Tense", "Warm")
#: How many chips each row offers at most (the phone shows five, scrolling; the notch four).
MAX_CHIPS = 24
#: A use counts half after this many days.
HALF_LIFE_DAYS = 90.0
#: How many sites a chip names for the client's same-site boost.
MAX_SITES = 5
#: Saves from one site with *The design* picked that make a later save from it a design save.
DESIGN_SITE_SAVES = 2
#: A technique file's move: a reading's name counts as this many uses; a name he gave counts as :data:`PERSON_NAMED`.
TECHNIQUE_WEIGHT = 0.5
PERSON_NAMED = 1.5

#: The nouns that make the word before them an ingredient ("flash lighting", "grainy texture").
INGREDIENT_NOUNS = frozenset("""
lighting light type typography typeface font fonts lettering grain texture textures collage palette colours colors
colour color layout grid gradient gradients illustration photography shot shots framing composition motion animation
transitions transition edit editing cut cuts shadows shadow contrast print printing
""".split())
#: Words before a noun that say how good it is or which one, never what it is ("nice lighting", "the type").
_NOT_A_MODIFIER = frozenset("""
the a an this that these those its it's his her their my your our of and or with nice good great cool beautiful
amazing lovely love loved like liked awesome pretty really very so such some any all great-looking best better
""".split())
#: Adverbs a feeling may start with, dropped ("feels very calm" -> "calm").
_SOFTENERS = frozenset("very so really super kinda quite rather a bit little somewhat oddly strangely weirdly".split())
#: Where a phrase ends.
_STOP = frozenset("and but with because so while though although which that when where if or".split())
_FEELS_LIKE = re.compile(r"\bfeels?\s+like\s+([^.,;:!?\n()]+)", re.IGNORECASE)
_FEELS = re.compile(r"\bfeels?\s+(?!like\b)([^.,;:!?\n()]+)", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
#: The longest "feels like" reference kept, in words ("an old zine from the nineties").
MAX_REFERENCE_WORDS = 5
_MAX_CHARS = 40


def _cap(text: str) -> str:
    """A chip as the sheet shows it: its first letter capitalised, the rest as he wrote it."""
    return text[:1].upper() + text[1:] if text else text


def _until_stop(words: list[str]) -> list[str]:
    out = []
    for w in words:
        if w.lower() in _STOP:
            break
        out.append(w)
    return out


def phrases(text: str | None) -> dict[str, list[str]]:
    """``{"feels": [...], "feels_like": [...], "ingredients": [...]}`` parsed from words he typed, by fixed patterns.
    Nothing is guessed past a pattern: a sentence that matches none gives nothing."""
    out: dict[str, list[str]] = {"feels": [], "feels_like": [], "ingredients": []}
    text = " ".join(str(text or "").split())
    if not text:
        return out
    for m in _FEELS_LIKE.finditer(text):
        words = _until_stop(_WORD.findall(m.group(1)))[:MAX_REFERENCE_WORDS]
        ref = " ".join(words)
        if ref and len(ref) <= _MAX_CHARS:
            out["feels_like"].append(_cap(ref))
    for m in _FEELS.finditer(text):
        words = _until_stop(_WORD.findall(m.group(1)))
        while words and words[0].lower() in _SOFTENERS:
            words = words[1:]
        if words and words[0].lower() not in _NOT_A_MODIFIER and len(words[0]) > 2:
            out["feels"].append(_cap(words[0].lower()))
    tokens = _WORD.findall(text)
    for i in range(1, len(tokens)):
        noun, before = tokens[i].lower(), tokens[i - 1].lower()
        if noun in INGREDIENT_NOUNS and before not in _NOT_A_MODIFIER and before not in INGREDIENT_NOUNS \
                and len(before) > 2 and before not in _STOP:
            out["ingredients"].append(_cap(f"{before} {noun}"))
    return out


def _host(url: str) -> str:
    from api.services import reading_hosts

    return reading_hosts.host_of(url).removeprefix("www.")


def _scan(entries) -> dict:
    """Every chip he used, by row and folded label: ``{row: {key: {label, ats, sites}}}``, plus the design saves per
    site. Built once per change of the episodes folder's headers."""
    from api.services import saved_why

    rows: dict[str, dict[str, dict]] = {"feels": {}, "feels_like": {}, "ingredients": {}}
    design: Counter = Counter()

    def add(row: str, label: str, at: str, site: str) -> None:
        label = " ".join(str(label or "").split())
        if not label or len(label) > _MAX_CHARS:
            return
        slot = rows[row].setdefault(label.casefold(), {"label": _cap(label), "ats": [], "sites": Counter()})
        if at >= max(slot["ats"], default=""):
            slot["label"] = _cap(label)   # the newest spelling he used
        slot["ats"].append(at)
        if site:
            slot["sites"][site] += 1

    for entry in entries:
        fm = entry.frontmatter or {}
        if not (fm.get("saved_why") or fm.get(saved_why.EARLIER_KEY)):
            continue
        site = _host(str(fm.get("url") or ""))
        for record in saved_why.records_of(fm):
            at = str(record.get("at") or "")
            for row in rows:
                for label in record.get(row) or ():
                    add(row, str(label), at, site)
            for row, found in phrases(record.get("text")).items():
                for label in found:
                    add(row, label, at, site)
            if site and "design" in (record.get("reasons") or ()):
                design[site] += 1
    return {"rows": rows, "design": design}


def _techniques(memory_path: Path) -> list[tuple[str, float]]:
    """The move names of the technique files (``design/techniques/*.md``), each with its weight: a name he gave there
    (``named_by: person``) above a reading's. Empty until looks_mechanism writes any; a file that will not parse is
    skipped."""
    from api.services import markdown_parser

    folder = Path(memory_path) / "design" / "techniques"
    out: list[tuple[str, float]] = []
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("*.md")):
        try:
            fm = markdown_parser.parse(path).frontmatter or {}
        except Exception:  # noqa: BLE001 — one odd file is no chip, never a failed sheet
            continue
        if fm.get("dropped"):
            continue
        name = " ".join(str(fm.get("name") or path.stem.replace("-", " ")).split())
        if name:
            out.append((name, PERSON_NAMED if str(fm.get("named_by") or "") == "person" else TECHNIQUE_WEIGHT))
    return out


def _weight(at: str, now: datetime) -> float:
    try:
        when = datetime.fromisoformat(at.replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        days = max(0.0, (now - when).total_seconds() / 86400.0)
    except ValueError:
        days = HALF_LIFE_DAYS * 4   # an answer with no readable time still counts, as an old one
    return 0.5 ** (days / HALF_LIFE_DAYS)


def options(memory_path: Path, *, now: datetime | None = None) -> dict:
    """The three rows' chips, best first, each ``{label, uses, last, sites}``; ``design_sites``: the sites with
    :data:`DESIGN_SITE_SAVES`+ saves where he picked *The design*; and the caps a client enforces. Never raises: a bank
    that cannot be read offers the cold start."""
    now = now or datetime.now(timezone.utc)
    try:
        scanned = bank_index.derived(Path(memory_path), "episodes", "save_taste", _scan)
    except Exception:  # noqa: BLE001 — chips are a suggestion, never an error
        scanned = {"rows": {"feels": {}, "feels_like": {}, "ingredients": {}}, "design": Counter()}
    out: dict = {}
    for row, slots in scanned["rows"].items():
        ranked = []
        for slot in slots.values():
            score = sum(_weight(a, now) for a in slot["ats"])
            ranked.append((score, max(slot["ats"], default=""), {
                "label": slot["label"], "uses": len(slot["ats"]), "last": max(slot["ats"], default="") or None,
                "sites": [s for s, _ in slot["sites"].most_common(MAX_SITES)]}))
        if row == "ingredients":
            have = {chip["label"].casefold() for _s, _l, chip in ranked}
            for name, weight in _techniques(memory_path):
                if name.casefold() not in have:
                    have.add(name.casefold())
                    ranked.append((weight, "", {"label": _cap(name), "uses": 0, "last": None, "sites": []}))
        # Best score first; among equals the newest, then by name.
        ranked.sort(key=lambda t: (-round(t[0], 9), _desc(t[1]), t[2]["label"].casefold()))
        chips = [chip for _s, _l, chip in ranked][:MAX_CHIPS]
        if row == "feels":
            have = {c["label"].casefold() for c in chips}
            chips += [{"label": w, "uses": 0, "last": None, "sites": []}
                      for w in GENERIC_FEELS if w.casefold() not in have][: max(0, MAX_CHIPS - len(chips))]
        out[row] = chips
    out["design_sites"] = sorted(s for s, n in scanned["design"].items() if n >= DESIGN_SITE_SAVES)
    out["max_items"] = 5
    out["max_chars"] = _MAX_CHARS
    return out


def _desc(at: str) -> tuple:
    """A sort key that puts a later ISO time first and no time last."""
    return (0, tuple(-ord(c) for c in at)) if at else (1, ())
