"""Entity pages as articles (G194; owner 2026-10-09: "check how gbrain works … they do markdowns and i always see them
as way longer. So we dont constraint the agents … but keep a history (git)").

A page has two halves. **Above the line** — the ``## Summary`` lead and the ``## Article`` sections — is compiled
prose, rewritten freely each time the page gains material, at the length the material gives it. **Below the line** —
``## Key Facts``, ``## History``, ``## Links``, ``## Open Questions``, ``## Related`` and the claims fence — is the
record: unioned deterministically, never shortened by the writer. The line is conceptual, not a ``---`` in the file:
a rule right after a paragraph is a setext heading, and every parser of the page already splits on ``## ``.

    ## Summary
    The lead: what it is, what it is to the owner, where it stands as of a date. One paragraph, no length cap.

    ## Article
    ### <a title that fits the page>
    Paragraphs with [[links]] inside the sentences.

    ## Key Facts / ## History / … (the record)

The writer (:func:`prompt`, Stage 3, behind ``page_articles_enabled``) is given the record as numbered inputs — facts,
dated History lines, what this update's conversations said, the page's earlier prose, current claims, open questions
— and returns JSON: the lead and the sections, each paragraph listing the inputs it was written from. Code then holds
the rails (:func:`parse`): a paragraph that cites no input it shares a word with is the model's own knowledge, not the
person's experience (G121), and is dropped; so is one with a relative time word (G194: written as of its own date) or
"the user" (G169); a ``[[link]]`` to no page is unwrapped. A lead that fails these rejects the whole article (the
page keeps today's merge). Provenance is per paragraph (G118): each kept paragraph carries the evidence rows of the
inputs it validly cites, under the paragraph's exact text guard (`section_provenance`), so a line is still one click
from where it came from and an edit unlinks it rather than recertifying it.

What the prose leaves out is never lost: every fact stays in Key Facts, every dated line in History, every claim in
its fence. The two kinds of prose that were not yet record — this update's incoming summary and, on a page's first
article, its old Summary — have each sentence the article does not visibly carry kept as a Key Fact
(:func:`retained`). The writer's own earlier lead and paragraphs are rewritten freely; git keeps every version.

The frontmatter ``article`` stamp (:func:`stamp`) hashes the lead and the Article as written. When they no longer
match (:func:`edited`), someone edited them: the page is the person's from then on (`entity_body.has_human_prose`),
additive-only, and the writer leaves it alone.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from api.services import claims, entity_body, evidence, fact_policy, page_citations, section_provenance, source_dates

SECTION = "Article"
FIELD = "article"            # frontmatter stamp
STAMP_VERSION = 1
PROMPT_VERSION = 3           # 2: an inferred claim input is marked, and worded as an inference (ruling 48 (16));
                             # 3: no em dash (owner 2026-12-01)
#: The mark an inferred claim input carries in the prompt (`page_citations.inferred`).
INFERRED = "(inferred)"
MIN_CONVERSATIONS = 2        # a page resting on this many conversations always gets the writer
# A page on one conversation gets it too when its record gives the writer this much to connect (owner 2026-10-17:
# "uncap what the agents can write to"); below it the page is a stub — a lead and a fact or two, which an article
# would only restate — and keeps the deterministic merge with no call. `Settings.page_article_min_material`.
MIN_MATERIAL = 4
_MATERIAL = frozenset({"fact", "history", "said", "claim", "question"})
MAX_EVIDENCE_PER_ITEM = 16   # rows recorded per paragraph (spans first); the inputs keep all of theirs

_RELATIVE = re.compile(r"\b(?:currently|now|nowadays|recently|lately|soon|these days|this (?:week|month|year)|"
                       r"right now|at the moment|at present)\b", re.I)
_THE_USER = re.compile(r"\bthe user(?:'s|’s)?\b", re.I)
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_BLOCK_START = re.compile(r"^\s*(?:#|[-*+]\s|>|\d+\.\s|```|~~~|\|)")
_TERMINAL = re.compile(r"""[.!?…]["'”’)\]]*$""")

# Sections a page of each type usually wants (owner: "a project, a person, a tool and a place want different
# sections"). Suggestions: the writer uses the ones the material fills, renames or adds one when the page needs it.
SUGGESTED_SECTIONS = {
    "person": ["Who they are", "With {owner}", "Work and projects together", "Where things stand"],
    "project": ["What it is", "{owner}'s part in it", "How it works", "How it developed", "Where it stands"],
    "company": ["What it is", "Connection to {owner}", "People", "Where things stand"],
    "tool": ["What it is", "How {owner} uses it", "Setup", "Problems and decisions"],
    "concept": ["What it is", "Why it matters to {owner}", "Where it comes up"],
    "location": ["The place", "{owner}'s connection to it", "Visits and plans"],
    "skill": ["What it is", "How {owner} practises it", "Progress"],
    "directory": ["What it holds", "How {owner} uses it"],
    "media": ["What it is", "Why {owner} saved it"],
    "deadline": ["What is due", "Where it stands"],
}

#: The writer's own short system message (perf report 2026-10-24, item 3): with none, a plan engine would send its
#: own default system prompt, ~2.3k tokens describing a coding agent.
SYSTEM = "You write pages of one person's private wiki from the record you are given, and answer in JSON."


def messages(prompt_text: str) -> list[dict]:
    """The writer's call: :data:`SYSTEM`, then the prompt."""
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt_text}]


PROMPT = """You are writing a page of a personal wiki: an article about one thing as it figures in one person's life.

Write from the INPUT only. Every input has an id. The record (facts, dated history, claims) stays on the page below
your article whatever you write, so the article is for reading: connected sentences, not a list.

WHAT TO RETURN (JSON only):
{"summary": {"text": "...", "from": ["f0", "h2"]},
 "sections": [{"title": "...", "paragraphs": [{"text": "...", "from": ["f3", "c1"]}]}]}

THE LEAD ("summary"): one paragraph that says what it is, what it is to OWNER (built it, uses it, works with them,
is deciding about it) and where it stands as of the latest dated input, naming that month and year.

THE SECTIONS: prose paragraphs under short plain titles. SUGGESTED_SECTIONS fit this kind of page; use the ones the
material fills, in a sensible order, rename one or add another when the page needs it, and leave out any the inputs
do not fill. Length follows the material: write everything the inputs support and nothing they do not. Many inputs
make a long article; a handful make a lead and perhaps one short section. Never pad, never repeat a sentence.

RULES
- "from" lists the ids of the inputs that sentence-by-sentence support the paragraph. A paragraph with no supporting
  input is not written. Never add background from your own knowledge: what the thing is in general belongs only as
  far as the inputs say it.
- Link other pages inside the sentences with [[Name]], using only names from LINKABLE, each the first time it comes
  up in a section.
- Dates: write as of when things were said, never as of today. Anything said more than 90 days before TODAY names its
  month and year ("In February 2025, ..."). Plans, intentions and states of mind always name when they were stated.
  When inputs disagree, the later dated one is where things stand and the earlier one is how they were. Never write
  "currently", "now", "recently", "soon", "these days" or "this week".
- earlier inputs are the page's previous prose: unverified background to rewrite freely, not to copy.
- An input that starts "(inferred)" is an agent's inference, not something said: word it as one ("seems to",
  "appears to"), never as a plain fact. Something that ended is said as ended in its own sentence ("until March").
- Name the owner as OWNER, never "the user". No markdown inside paragraphs except [[links]], **bold** and `code`;
  no bullet lists, no headings, no tables.
- Never use an em dash. Write a comma, a colon, a period or parentheses instead.
"""


# --------------------------------------------------------------------------- the stamp


def _halves(sections: dict) -> tuple[str, str]:
    return (str(sections.get("Summary") or "").strip(), str(sections.get(SECTION) or "").strip())


def _stamp_hash(sections: dict) -> str:
    lead, article = _halves(sections)
    return evidence.body_hash(lead + "\n\x00\n" + article)


def stamp(frontmatter: dict, sections: dict, *, written: str | None = None) -> None:
    """Record that the page's Summary and Article are the writer's, as they stand in ``sections``."""
    frontmatter[FIELD] = {"v": STAMP_VERSION, "hash": _stamp_hash(sections),
                          "written": written or date.today().isoformat()}


def stamped(frontmatter: dict, sections: dict) -> bool:
    """The lead and the Article (which may be empty: a lead-only article) are exactly what the writer last wrote."""
    raw = (frontmatter or {}).get(FIELD)
    if not _halves(sections or {})[0] or not isinstance(raw, dict) or raw.get("v") != STAMP_VERSION:
        return False
    return raw.get("hash") == _stamp_hash(sections)


def edited(frontmatter: dict, sections: dict) -> bool:
    """An Article the writer did not leave as it is: a hand-written one, or a machine one edited since."""
    return bool(_halves(sections or {})[1]) and not stamped(frontmatter, sections)


def carry_stamp(frontmatter: dict, old_body: str, new_body: str) -> None:
    """Another machine writer changed the prose mechanically (a renamed page's ``[[links]]``): keep the stamp valid
    when it was valid before, so the page does not read as hand-edited. An edited page stays edited."""
    old = entity_body.parse_sections(claims.strip_claims_block(old_body or ""))
    if stamped(frontmatter, old):
        written = (frontmatter.get(FIELD) or {}).get("written")
        stamp(frontmatter, entity_body.parse_sections(claims.strip_claims_block(new_body or "")), written=written)


def eligible(frontmatter: dict, change_sources) -> bool:
    """Rests on at least :data:`MIN_CONVERSATIONS` conversations once this update lands: always gets an article."""
    sources = {str(e) for e in (frontmatter or {}).get("source_episodes") or [] if e}
    sources |= {str(e) for e in change_sources or [] if e}
    return len(sources) >= MIN_CONVERSATIONS


def material(inputs: "Inputs") -> int:
    """What the writer has to connect: the record's facts, dated lines, questions and claims, and what this update
    said — never the page's own earlier prose or its links."""
    return sum(1 for s in inputs.sources if s.kind in _MATERIAL)


def worth_writing(frontmatter: dict, change_sources, inputs: "Inputs", *, min_material: int | None = None) -> bool:
    """Gets an article: rests on 2+ conversations (:func:`eligible`), or its record already holds
    ``min_material`` inputs (:data:`MIN_MATERIAL`) — a page promoted on one long conversation is not a stub. The
    writer's rails are the same either way: nothing without a cited input, never padded (`parse`)."""
    if eligible(frontmatter, change_sources):
        return True
    floor = MIN_MATERIAL if min_material is None else max(0, int(min_material))
    return material(inputs) >= max(1, floor)


# --------------------------------------------------------------------------- the record half


def record_sections(prose_body: str, entity_type: str, new_fields: dict) -> dict:
    """The page's record after this update — Key Facts, History, Links, Open Questions (and Related as it is), each
    unioned with the extraction's by the same deterministic merge every writer uses — without the lead or Article."""
    sections = entity_body.upgrade_legacy_to_v2(prose_body, entity_type)
    sections.pop("Summary", None)
    sections.pop(SECTION, None)
    original = dict(sections)
    fields = {k: v for k, v in (new_fields or {}).items() if k not in ("summary", "description")}
    merged = entity_body.merge_sections_fallback(sections, {**fields, "summary": ""})
    # A legacy writer's free text inside a list section ("The deploy target moved …" under Key Facts, not a bullet) is
    # record too, and the bullet merge would drop it: such a section keeps its text exactly, with only the new bullets
    # appended (`entity_orientation.compose`'s rule).
    for title in ("Key Facts", "History", "Links", "Open Questions"):
        text = original.get(title, "")
        if _has_free_text(text):
            seen = {entity_body._normalize_fact(i) for i in entity_body._bullet_lines(text)}
            added = [i for i in entity_body._bullet_lines(merged.get(title, ""))
                     if entity_body._normalize_fact(i) not in seen]
            merged[title] = text + ("\n" + entity_body._bullets_block(added) if added else "")
    return merged


def _has_free_text(text: str) -> bool:
    """A line in a list section that is neither a bullet nor a bullet's indented continuation."""
    return any(line.strip() and not line[:1].isspace() and not line.lstrip().startswith(("- ", "* "))
               for line in (text or "").splitlines())


def free_text(prose_body: str) -> list[str]:
    """The free-text lines of a page's list sections (what :func:`record_sections` keeps verbatim), so the writer is
    given them as inputs too."""
    sections = entity_body.parse_sections(prose_body or "")
    return [line.strip() for title in ("Key Facts", "History", "Links", "Open Questions")
            for line in (sections.get(title) or "").splitlines()
            if line.strip() and not line[:1].isspace() and not line.lstrip().startswith(("- ", "* "))]


# --------------------------------------------------------------------------- inputs


@dataclass
class Source:
    id: str
    kind: str             # fact | history | said | earlier | claim | question | link
    text: str
    said_on: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    retain: bool = False  # orientation text that is not yet record: kept as a Key Fact unless the article carries it
    group: tuple[str, str] | None = None   # a claim's (predicate, object): what :func:`fit` folds by
    heard: int = 1        # conversations a folded claim input stands for (:func:`fit`)
    owed: bool = False    # a Key Fact an earlier batch's merge made of what an update said (`prose_owed`)


@dataclass
class Inputs:
    sources: list[Source]
    data: dict

    def by_id(self) -> dict[str, Source]:
        return {s.id: s for s in self.sources}


def _ev_dicts(evs) -> list[dict]:
    out = []
    for ev in evs or []:
        row = ev.to_dict() if hasattr(ev, "to_dict") else dict(ev)
        if row not in out:
            out.append(row)
    return out


def _days(evs) -> list[str]:
    days = {source_dates.parse_day(row.get("episode")) for row in evs}
    return sorted(d.isoformat() for d in days if d)


def _records(entity: dict, fields=("summary", "description", "key_facts")) -> dict[str, list[dict]]:
    """The extraction's transient G118 inputs, by exact text."""
    out: dict[str, list[dict]] = {}
    for record in (entity or {}).get(section_provenance.INPUTS) or []:
        if record.get("field") in fields:
            rows = out.setdefault(str(record.get("text") or "").strip(), [])
            rows += [ev for ev in record.get("evidence") or [] if ev not in rows]
    return out


def build(*, name: str, entity_type: str, frontmatter: dict, original_body: str, record: dict,
          incoming: dict, today: str, update_days: list[str], owner: str | None = None,
          linkable=(), same_page=None, owed_said=frozenset()) -> Inputs:
    """The writer's numbered inputs and the prompt's data. ``original_body`` is the page as read (claims included),
    ``record`` its record half after this update (:func:`record_sections`), ``incoming`` the extraction's fields.
    ``owed_said`` (`prose_owed.said_hashes`): the Key Facts an earlier batch's merge made of what its update said, while
    the page waited for this write. They are inputs of that kind, what was said, kept as Key Facts only when the
    article does not carry them, exactly as if this write had come in their batch."""
    prose = claims.strip_claims_block(original_body or "")
    page = entity_body.parse_sections(prose)
    matched = section_provenance.matched(frontmatter or {}, original_body or "")
    scanned = section_provenance.scan(original_body or "")

    def page_rows(section: str, text: str) -> list[dict]:
        item = section_provenance._item(text, ())
        proof = matched.get(section, {}).get(item.key)
        return _ev_dicts(proof[1]) if proof and proof[0] == item.text_hash else []

    incoming_rows = _records(incoming)
    sources: list[Source] = []

    counts: dict[str, int] = {}

    def add(prefix: str, kind: str, text: str, rows: list[dict], said_on=None, retain=False, group=None,
            owed=False) -> None:
        text = " ".join(str(text or "").split()) if kind != "fact" and not owed else str(text or "").strip()
        if not text:
            return
        count = counts.get(prefix, 0)
        counts[prefix] = count + 1
        sources.append(Source(f"{prefix}{count}", kind, text, said_on if said_on is not None else _days(rows),
                              rows, retain, group, owed=owed))

    first_article = not str(page.get(SECTION) or "").strip()
    # A legacy page's opening text (before any `## `) is its lead: `upgrade_legacy_to_v2` reads it the way
    # `record_sections` does, so it reaches the writer and, on a first article, is kept as Key Facts if uncarried.
    old_lead = str(entity_body.upgrade_legacy_to_v2(prose, entity_type).get("Summary") or "").strip()
    lead_item = next(iter(scanned.get("summary", [])), None)
    lead_rows = page_rows("summary", lead_item.text) if lead_item else []
    for sentence in entity_body._summary_sentences(old_lead):
        add("p", "earlier", sentence, lead_rows, retain=first_article)
    for item in scanned.get("article", []):
        add("p", "earlier", item.text, page_rows("article", item.text))

    said = str(incoming.get("summary") or incoming.get("description") or "").strip()
    said_rows = incoming_rows.get(said, [])
    for sentence in entity_body._summary_sentences(said):
        add("s", "said", sentence, said_rows, said_on=list(update_days), retain=True)

    if owed_said:
        from api.services import prose_owed

    for fact in entity_body._bullet_lines(record.get("Key Facts", "")):
        rows = page_rows("key_facts", fact) or list(incoming_rows.get(fact.strip(), []))
        if owed_said and prose_owed.said_hash(fact) in owed_said:
            add("s", "said", fact, rows, said_on=_days(rows) or list(update_days), retain=True, owed=True)
            continue
        add("f", "fact", fact, rows, said_on=_days(rows) or (list(update_days) if fact.strip() in incoming_rows
                                                                else []))
    for line in free_text(prose):
        add("f", "fact", line, [])   # free text a legacy writer left in a list section: kept on the page as is
    for line in entity_body._bullet_lines(record.get("History", "")):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})", line.strip())
        add("h", "history", line, page_rows("history", line), said_on=[m.group(1)] if m else None)
    for line in entity_body._bullet_lines(record.get("Open Questions", "")):
        add("q", "question", line, page_rows("open_questions", line))
    for line in entity_body._bullet_lines(record.get("Links", "")):
        add("l", "link", line, [])

    now = source_dates.parse_day(today) or date.today()
    try:
        # Ruling 64: what the person marked in a book is kept word for word and no writer reads it, so it never counts as
        # material for an article and its words never reach prose, which the `sources` scope does not gate.
        current = [c for c in claims.parse_claims(original_body or "")
                   if claims.is_current(c, now=now) and not claims.is_record(c) and not claims.is_mark(c)]
    except Exception:  # noqa: BLE001 - a fence that cannot be read costs the claims as inputs, never the article
        current = []
    for claim in current:
        rows = _ev_dicts(claim.evidence)
        # Ruling 48 (16), DR-80: what an agent only inferred is worded as an inference — the input says so.
        text = f"{INFERRED} {claim.text}" if page_citations.inferred(claim) else claim.text
        if note := claims.unsure_note(claim):
            text = f"{text} ({note})"
        add("c", "claim", text, rows, said_on=[claim.valid_from] if claim.valid_from else _days(rows),
            group=(claim.predicate or "", claim.object or claim.text))

    owner_name = owner or "the person whose wiki this is"
    suggested = [t.format(owner=owner_name) for t in SUGGESTED_SECTIONS.get(entity_type, ["What it is",
                                                                                           "Where it stands"])]
    links = sorted({str(n) for n in linkable if n and str(n).strip() and str(n).lower() != name.lower()})
    data = {
        "TODAY": today, "OWNER": owner_name, "NAME": name, "TYPE": entity_type,
        "PAGE_FIRST_MENTIONED": str((frontmatter or {}).get("created") or "unknown")[:10],
        "THIS_UPDATE_SAID_ON": list(update_days) or ["unknown"],
        "SUGGESTED_SECTIONS": suggested, "LINKABLE": links,
        "INPUT": [{"id": s.id, "kind": s.kind, "text": s.text, **({"said_on": s.said_on} if s.said_on else {})}
                  for s in sources],
    }
    fixes = _corrections(frontmatter)
    if fixes:
        data["CORRECTIONS"] = fixes
    spellings = same_spellings(sources, same_page) if same_page is not None else []
    if spellings:
        data["SAME_PAGE"] = spellings
    return Inputs(sources, data)


def _corrections(frontmatter: dict) -> list[dict]:
    """G198: the page's pinned corrections (``page_edits``), for the writer to respect. The writer's output gets them
    applied anyway; telling it keeps a sentence from being built around the wrong words."""
    raw = (frontmatter or {}).get("corrections")
    return [{"replaced": r["old"], "with": r["new"]} for r in raw if isinstance(r, dict)
            and isinstance(r.get("old"), str) and r["old"] and isinstance(r.get("new"), str)] if isinstance(raw, list) else []


_CORRECTIONS_RULE = ("\n- CORRECTIONS lists fixes made to this page's words: always write each `with`, never its "
                     "`replaced`.")


_SAME_PAGE_RULE = ("\n- SAME_PAGE lists names the INPUT writes for one page: each `as` is another name of `is`, one "
                   "thing. Write it once, under the `is` name; never present the names as different people or "
                   "things, and never say the record names it differently or lists it again.")

#: Spellings listed to the writer at most (a page whose record links one page under dozens of names).
MAX_SAME_PAGE = 40


def same_spellings(sources, names) -> list[dict]:
    """The spellings the inputs link for a page that has another name: ``[{"as": "Girlfriend", "is": "Alice Example"}]``,
    from the links in the inputs' own text. ``names`` is a `link_names.Scope`: only a spelling exactly one page answers
    to AND this page reads as that page (its own name or id in another form, or a page it already relates to) — a
    generic alias another conversation used for someone else is never declared "one page". The inputs keep the words
    the page holds; this tells the writer they name one page."""
    found: dict[str, str] = {}
    for source in sources:
        for match in _WIKILINK.finditer(source.text):
            spelled = match.group(1).strip()
            name = names.canonical(spelled)
            if name and name != spelled:
                found.setdefault(spelled, name)
    return [{"as": a, "is": found[a]} for a in sorted(found)[:MAX_SAME_PAGE]]


def _item(source: Source) -> dict:
    return {"id": source.id, "kind": source.kind, "text": source.text,
            **({"said_on": source.said_on} if source.said_on else {})}


def _size(item) -> int:
    return len(json.dumps(item, ensure_ascii=False, indent=0)) + 2


def _fold_claims(sources: list[Source]) -> list[Source]:
    """Claims sharing a predicate and an object as one input: the latest one's text and how many conversations said
    it, the first and last day, and every row of evidence (a paragraph that cites it keeps up to
    :data:`MAX_EVIDENCE_PER_ITEM`). Every other input as it was, ids renumbered so they stay in order."""
    out: list[Source] = []
    groups: dict[tuple[str, str], list[Source]] = {}
    for source in sources:
        if source.kind == "claim" and source.group:
            if source.group not in groups:
                groups[source.group] = []
                out.append(source)   # its place in the list
            groups[source.group].append(source)
        else:
            out.append(source)
    folded: list[Source] = []
    n = 0
    for source in out:
        if source.kind != "claim" or not source.group:
            folded.append(source)
            continue
        members = groups[source.group]
        days = sorted({d for m in members for d in m.said_on})
        rows: list[dict] = []
        for m in members:
            rows += [r for r in m.evidence if r not in rows]
        episodes = {r.get("episode") for r in rows if r.get("episode")}
        conversations = (len(episodes) or len(days)) if len(members) > 1 else 0
        latest = max(enumerate(members), key=lambda im: (max(im[1].said_on) if im[1].said_on else "", im[0]))[1]
        text = latest.text + (f" (said in {conversations} conversations)" if conversations > 1 else "")
        folded.append(Source(f"c{n}", "claim", text, [days[0], days[-1]] if len(days) > 2 else days, rows,
                             False, source.group, max(conversations, 1)))
        n += 1
    return folded


def fit(inputs: Inputs, *, max_chars: int, people=()) -> Inputs:
    """Inputs whose prompt fits ``max_chars`` — the page's own record, never clipped mid-input (owner page,
    2026-10-14: ~5,900 activity claims put the owner's page over the budget, so it never got an article).

    Unchanged when the prompt already fits. Otherwise, in order, until it fits:

    1. claims sharing a predicate and an object fold into one input (:func:`_fold_claims`);
    2. claim inputs are left out, a log's before a fact's — ``entity_body.is_log``: a predicate whose stems
       positively say activity, in a family held for more than a few objects; when unsure, a fact — unless its object
       is one of ``people`` (the person pages: who is in a life is never a log) —
       and within each, the ones said in the fewest conversations, then the longest ago, first;
    3. then History lines, the oldest first.

    This update's words, the page's earlier lead and article, its facts, questions and links are never left out:
    when they alone are over the budget, the result still is, and :func:`prompt` refuses it (today's merge). Nothing
    left out of the prompt leaves the page — the record keeps every claim and line. LINKABLE keeps only the names a
    kept input mentions (a link must come from an input anyway)."""
    if prompt(inputs, max_chars=max_chars) is not None:
        return inputs
    sources = _fold_claims(inputs.sources)
    families: dict[str, set[str]] = {}   # objects per family of meaning (free-form predicates)
    for source in sources:
        if source.kind == "claim" and source.group:
            families.setdefault(entity_body.relation_family(source.group[0]), set()).add(source.group[1])

    def claim_order(source: Source):
        predicate = source.group[0] if source.group else ""
        log = (entity_body.is_log(predicate, len(families.get(entity_body.relation_family(predicate), ())))
               and not (source.group and source.group[1] in people))
        return (0 if log else 1, source.heard, max(source.said_on) if source.said_on else "")

    drop_order = sorted((s for s in sources if s.kind == "claim"), key=claim_order)
    drop_order += sorted((s for s in sources if s.kind == "history"),
                         key=lambda s: (max(s.said_on) if s.said_on else "", s.id))
    links = list(inputs.data.get("LINKABLE") or [])
    # Measured by the function that builds the prompt (`_text`), rules included: a second way of adding it up once
    # left out the rules a page with CORRECTIONS or SAME_PAGE gets, so a page over the budget by less than those
    # rules was never trimmed further and this loop never ended (2026-11-26: a night's run spun on the owner's page).
    overhead = len(_text(Inputs([], dict(inputs.data, INPUT=[], LINKABLE=[]))))
    sizes = {s.id: _size(_item(s)) for s in sources}
    kept = {s.id for s in sources}

    def linkable(keep: set[str]) -> list[str]:
        said = " ".join(s.text.lower() for s in sources if s.id in keep)
        return [name for name in links if name.lower() in said]

    nxt = 0
    over = overhead + sum(sizes.values()) - max_chars   # LINKABLE shrinks with the inputs: measured below
    while True:
        while over > 0 and nxt < len(drop_order):   # the estimate: each input's own JSON, as the prompt dumps it
            kept.discard(drop_order[nxt].id)
            over -= sizes[drop_order[nxt].id]
            nxt += 1
        chosen = [s for s in sources if s.id in kept]
        trimmed = Inputs(chosen, dict(inputs.data, LINKABLE=linkable(kept), INPUT=[_item(s) for s in chosen]))
        length = len(_text(trimmed))
        if length <= max_chars or nxt >= len(drop_order):
            return trimmed
        # Still over: by exactly this much, and by one input at the very least — every pass leaves an input out, so the
        # loop ends whatever the estimate missed.
        over = max(length - max_chars, 1)


def _text(inputs: Inputs) -> str:
    """The writer's whole prompt for these inputs, whatever its length: the one place its words are put together, so
    :func:`prompt` and :func:`fit` can never measure two different texts."""
    rules = PROMPT.replace("OWNER", inputs.data["OWNER"])
    if inputs.data.get("CORRECTIONS"):
        rules = rules.rstrip("\n") + _CORRECTIONS_RULE + "\n"
    if inputs.data.get("SAME_PAGE"):
        rules = rules.rstrip("\n") + _SAME_PAGE_RULE + "\n"
    return rules + "\nDATA:\n" + json.dumps(inputs.data, ensure_ascii=False, indent=0)


def prompt(inputs: Inputs, *, max_chars: int) -> str | None:
    """The writer's prompt, or ``None`` when it is over ``max_chars`` (never clipped: the latest dated input could be
    the part cut). The page then keeps the deterministic merge."""
    text = _text(inputs)
    return text if len(text) <= max_chars else None


# --------------------------------------------------------------------------- the answer


@dataclass
class Paragraph:
    text: str
    cites: list[str]
    evidence: list[dict]


@dataclass
class Written:
    lead: Paragraph
    sections: list[tuple[str, list[Paragraph]]]
    dropped: dict[str, int]

    def paragraphs(self) -> list[Paragraph]:
        return [self.lead] + [p for _t, ps in self.sections for p in ps]

    def markdown(self) -> str:
        return "\n\n".join(f"### {title}\n\n" + "\n\n".join(p.text for p in paras) for title, paras in self.sections)


def _words(text: str, name_words) -> frozenset[str]:
    return fact_policy._profile(text)[0] - name_words


def _known(known) -> set[str]:
    return {str(k).strip().lower() for k in known or () if str(k).strip()}


def _unlink(text: str, known: set[str]) -> tuple[str, int]:
    count = 0

    def repl(m):
        nonlocal count
        if m.group(1).strip().lower() in known:
            return m.group(0)
        count += 1
        return m.group(2) or m.group(1)

    return _WIKILINK.sub(repl, text), count


def _clean(text) -> str | None:
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or re.search(r"\n\s*\n", text) or "```" in text or _BLOCK_START.match(text):
        return None
    return " ".join(text.split())


def _evidence(cited: list[Source]) -> list[dict]:
    rows: list[dict] = []
    for source in cited:
        rows += [r for r in source.evidence if r not in rows]
    rows.sort(key=lambda r: r.get("kind") == "reasoning")  # spans first
    return rows[:MAX_EVIDENCE_PER_ITEM]


def _paragraph(raw, by_id: dict[str, Source], name_words, known: set[str], dropped: dict) -> Paragraph | None:
    if not isinstance(raw, dict):
        dropped["malformed"] = dropped.get("malformed", 0) + 1
        return None
    text = _clean(raw.get("text"))
    if text is None:
        dropped["malformed"] = dropped.get("malformed", 0) + 1
        return None
    if _RELATIVE.search(text):
        dropped["relative_time"] = dropped.get("relative_time", 0) + 1   # G194
        return None
    if _THE_USER.search(text):
        dropped["the_user"] = dropped.get("the_user", 0) + 1             # G169
        return None
    if not _TERMINAL.search(text):
        dropped["unfinished"] = dropped.get("unfinished", 0) + 1
        return None
    text, unlinked = _unlink(text, known)
    if unlinked:
        dropped["links_unwrapped"] = dropped.get("links_unwrapped", 0) + unlinked
    words = _words(text, name_words)
    cites, cited = [], []
    for ident in raw.get("from") or []:
        source = by_id.get(str(ident).strip()) if isinstance(ident, (str, int)) else None
        if source is None or source.id in cites:
            continue
        own = _words(source.text, name_words)
        if own and not own & words:
            continue   # cites an input it shares no word with: not where this paragraph came from
        cites.append(source.id)
        cited.append(source)
    if not cites:
        dropped["uncited"] = dropped.get("uncited", 0) + 1                # G121: not from the person's record
        return None
    return Paragraph(text, cites, _evidence(cited))


def parse(raw, inputs: Inputs, *, name: str, aliases=(), known=()) -> Written | None:
    """The model's answer as a validated article, or ``None`` (the page keeps the deterministic merge). ``known``:
    the names, aliases and ids of the bank's pages, which a ``[[link]]`` must name."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return None
    if not isinstance(raw, dict):
        return None
    by_id = inputs.by_id()
    name_words = frozenset().union(*(fact_policy._profile(str(n))[0] for n in (name, *aliases) if n))
    known_names = _known(known) | _known([name, *aliases])
    dropped: dict[str, int] = {}
    lead = _paragraph(raw.get("summary"), by_id, name_words, known_names, dropped)
    if lead is None:
        return None
    sections: list[tuple[str, list[Paragraph]]] = []
    canonical = {t.lower() for t in entity_body.CANONICAL_SECTIONS} | {"description"}
    for section in raw.get("sections") or []:
        if not isinstance(section, dict):
            continue
        title = " ".join(str(section.get("title") or "").lstrip("# ").split())
        if (not title or len(title) > 80 or title.lower() in canonical or "[[" in title or "`" in title
                or _RELATIVE.search(title)):
            dropped["bad_title"] = dropped.get("bad_title", 0) + 1
            continue
        paras = [p for p in (_paragraph(r, by_id, name_words, known_names, dropped)
                             for r in section.get("paragraphs") or []) if p]
        if not paras:
            continue
        existing = next((ps for t, ps in sections if t.lower() == title.lower()), None)
        if existing is not None:
            existing.extend(paras)
        else:
            sections.append((title, paras))
    return Written(lead, sections, dropped)


def retained(inputs: Inputs, written: Written, *, name: str = "", aliases=()) -> list[str]:
    """The orientation sentences that are not yet record (this update's summary; a first article's old Summary) and
    that no kept paragraph visibly carries: they become Key Facts. Carried = cited by a paragraph that has most of
    its words (:func:`_carried`: three in five, at least two, and every name in it) and every number, negation and
    tense or status word it has (`fact_policy.compatible`, the orientation synthesis's floor). Anything less is kept:
    a duplicate in the record is cheaper than a lost sentence."""
    name_words = frozenset().union(*(fact_policy._profile(str(n))[0] for n in (name, *aliases) if n))
    citing: dict[str, list[str]] = {}
    for paragraph in written.paragraphs():
        for ident in paragraph.cites:
            citing.setdefault(ident, []).append(paragraph.text)
    out = []
    for source in inputs.sources:
        if not source.retain:
            continue
        carried = any(_carried(source.text, text, name_words) for text in citing.get(source.id, []))
        if not carried:
            out.append(source.text)
    return out


_NAME_TOKEN = re.compile(r"\[\[([^\]|]+)|(?<=\s)([A-Z][\w'’-]*)|([\w]+-[\w-]+)")


def _carried(sentence: str, paragraph: str, name_words) -> bool:
    """``paragraph`` says what ``sentence`` says, as far as words can tell: it shares at least three in five of the
    sentence's content words (at least two; one for a one-word sentence), every name the sentence uses (a
    ``[[link]]``, a capitalised word after the first, a hyphenated name) and nothing `fact_policy.compatible` forbids."""
    own = _words(sentence, name_words)
    theirs = _words(paragraph, name_words)
    need = max(min(2, len(own)), -(-3 * len(own) // 5))
    if len(own & theirs) < need or not fact_policy.compatible(sentence, paragraph):
        return False
    for m in _NAME_TOKEN.finditer(" " + sentence):
        token = next(g for g in m.groups() if g)
        if not _words(token, name_words) <= theirs:
            return False
    return True


def records(written: Written) -> list[dict]:
    """G118 inputs for the written prose: the lead as ``summary``, each paragraph as ``article``, with the evidence of
    the inputs it validly cites (`section_provenance.refresh` keeps them under each item's exact text guard)."""
    out = []
    if written.lead.evidence:
        out.append({"field": "summary", "text": written.lead.text, "evidence": list(written.lead.evidence)})
    for _title, paras in written.sections:
        for p in paras:
            if p.evidence:
                out.append({"field": "article", "text": p.text, "evidence": list(p.evidence)})
    return out


def payload(inputs: Inputs, written: Written, *, name: str = "", aliases=()) -> dict:
    """What Stage 3 hands Stage 5 on the change (``change["article"]``): plain data, decided once."""
    keep = retained(inputs, written, name=name, aliases=aliases)
    out = {"lead": written.lead.text, "markdown": written.markdown(), "records": records(written),
           "retain": keep, "dropped": dict(written.dropped), "prompt_version": PROMPT_VERSION}
    # What an earlier batch's merge kept as Key Facts and this article now carries leaves Key Facts (`prose_owed`):
    # the page reads as if the article had been written in that batch.
    carried = [s.text for s in inputs.sources if s.owed and s.text not in set(keep)]
    if carried:
        out["carried"] = carried
    return out


def compose(prose_body: str, entity_type: str, new_fields: dict, article: dict) -> dict:
    """Stage 5's page: the record half merged as Stage 3 saw it, then the written lead and Article, then the
    orientation sentences the article did not carry as Key Facts."""
    sections = record_sections(prose_body, entity_type, new_fields)
    if article.get("carried"):
        gone = {entity_body._normalize_fact(t) for t in article["carried"]}
        lines = entity_body._bullet_lines(sections.get("Key Facts", ""))
        if not _has_free_text(sections.get("Key Facts", "")) and any(entity_body._normalize_fact(l) in gone for l in lines):
            kept = [l for l in lines if entity_body._normalize_fact(l) not in gone]
            if kept:
                sections["Key Facts"] = entity_body._bullets_block(kept)
            else:
                sections.pop("Key Facts", None)
    sections["Summary"] = article["lead"]
    if article.get("markdown"):
        sections[SECTION] = article["markdown"]
    if article.get("retain"):
        facts = sections.get("Key Facts", "")
        if _has_free_text(facts):   # keep a legacy writer's free text exactly; append only what is new
            seen = {entity_body._normalize_fact(i) for i in entity_body._bullet_lines(facts)}
            added = [f for f in dict.fromkeys(article["retain"]) if entity_body._normalize_fact(f) not in seen]
            sections["Key Facts"] = facts + ("\n" + entity_body._bullets_block(added) if added else "")
        else:
            sections["Key Facts"] = entity_body._merge_facts(facts, list(article["retain"]))
    return sections
