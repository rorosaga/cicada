"""What stays on a very long page (`facts_ledger`, G290): which facts matter now, decided with no model.

A fact ages at the pace of its class, as the memory's own fading does (`decay_policy`): what a person is, has, likes or
studies outlives what they asked for last week. For each line of the list:

* **The basics first** (:func:`basics`). What the claims hold as lasting and have heard in more than one conversation
  (where the person lives, what they studied) keeps its clearest line; for who is who to them, and for a place or a date
  true for life, once is enough, as it is for a fact the person kept. Up to :data:`BASICS_SHARE` of the page.
* **Its class** (:func:`weigh`). Sleep has already read a class for the claims (evergreen, durable, active, volatile;
  ruling 94), by meaning and in any language. A line said in the same conversation as a claim, holding its object and its
  verb, takes that claim's class. Most lines have no such claim, so the classes teach the rest: over the owner's page and
  this one, how often each word stands in a lasting claim and how often in a passing one (:class:`Words`, plain counts).
  No word is listed here, so no language is favoured. A memory whose claims were never read ranks by day alone.
* **Its day**: the newest conversation that says it. With no source row, the day its words name, else
  :data:`UNKNOWN_DAYS` before the fact above it (new facts go last on a page). A day still ahead is its day.
* **Near-copies** (:func:`_groups`). Of lines that say almost the same thing, the newest takes the place and the rest go
  after every other fact (a basic keeps its plainest line instead). Nothing is joined or changed: every line stays word for word. The group's weeks count together:
  a thing said again over many weeks ages slower (`decay_policy.stability`).
* **Crowding**: the more lines about one thing already rank higher, the older the next one counts (:data:`CROWD`).
* A bare question and one more line introducing the memory's owner go last.

Confidence is never read.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from api.services import decay_policy, fact_policy, facts_ledger
from api.services.facts_ledger import Fact

#: How much older than the fact before it one with no known day counts, in days.
UNKNOWN_DAYS = 60
#: Added to every age, so a fact's class matters on the day it is said too.
FRESH_DAYS = 7
#: The slowest pace: what never fades still gives way to the present, over years.
SLOWEST = 0.01
#: Fewer classed claims than this teach nothing: every fact ages alike.
CLASSED_MIN = 200
#: How much of a line's opening clause a claim heard once must account for.
PLAIN = 0.6
#: The most of a page its basics may take.
BASICS_SHARE = 1 / 3
#: How much of the shorter line's words the longer one must hold for the two to be near-copies.
SAME = 0.7
#: How much the words of one line lean on each other: 0 counts each as if alone, 1 takes their average.
LEAN = 0.25
#: So many lines about one thing (the line's word most common on the page) before each further one counts twice as old,
#: then three times: a page is about more than its busiest subject.
CROWD = 10
#: "Owns Cicada, …" and "Owner of Cicada; …" are one thing whatever follows, when the clause says no more than this.
CLAUSE_WORDS = 3

_CLASSES = tuple(c.value for c in decay_policy.DecayClass)
_NAMED_DAY = re.compile(r"\b\d{4}-\d\d(?:-\d\d)?\b")
_DAY = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_EPISODE_DAY = re.compile(r"(20\d{2}-\d{2}-\d{2})")
_CLAUSE = re.compile(r"[,;:(\u2014]")


def is_moment(text: str) -> bool:
    """A fact that is a bare question ("asked whether X works"): a moment in a conversation, which the conversation holds.
    A request says what somebody wants, so it is ranked like any other fact."""
    return fact_policy.only_a_question(text)


#: "Owner of this memory; …", "<name> is the owner of this memory, who …": the reading prompt's own words for the person
#: (`entity_extractor`, "THE OWNER OF THIS MEMORY"), written once more by nearly every conversation.
_INTRODUCES = re.compile(r"^(?:[^.;]{1,60}?\b(?:is|was),? )?(?:the |an )?owner of (?:this|the)(?: \w+)? memory\b", re.IGNORECASE)


def is_introduction(text: str) -> bool:
    """A line that only introduces the person as the memory's owner, for one conversation: the page is theirs already."""
    return bool(_INTRODUCES.match(text))


# --------------------------------------------------------------------------- words


def _words(text: str, names: frozenset[str] = frozenset()) -> list[str]:
    """The line's words in order, without days, numbers, small words and the page's own names."""
    return [w for w in fact_policy._sequence(_NAMED_DAY.sub(" ", text))
            if w not in names and not any(c.isdigit() for c in w)]


def names_of(frontmatter: dict) -> frozenset[str]:
    aliases = frontmatter.get("aliases")
    said = [frontmatter.get("name"), *(aliases if isinstance(aliases, list) else [])]
    return frozenset(w for n in said if n for w in _words(str(n)))


def _marks(text: str, names: frozenset[str]) -> set[str]:
    """What :class:`Words` counts of a line: its words, which one opens it, and whether it names a day or a number."""
    words = _words(text, names)
    marks = set(words)
    if words:
        marks.add("^" + words[0])
    if _NAMED_DAY.search(text):
        marks.add("#day")
    if re.search(r"\d", _NAMED_DAY.sub(" ", text)):
        marks.add("#number")
    return marks


class Words:
    """How often each word stands in a claim of each class: naive Bayes over counts, nothing learned beyond them."""

    def __init__(self):
        self.classes: Counter = Counter()
        self.words: dict[str, Counter] = defaultdict(Counter)

    def add(self, marks, cls: str) -> None:
        self.classes[cls] += 1
        for mark in marks:
            self.words[mark][cls] += 1

    def pace(self, marks) -> float:
        """The class multiplier (`decay_policy.claim_multiplier`) this line is expected to have."""
        total = sum(self.classes.values())
        logs = {c: math.log((self.classes[c] + 1) / (total + len(_CLASSES))) for c in _CLASSES}
        known = [seen for m in marks if (seen := self.words.get(m)) is not None and sum(seen.values()) >= 3]
        for seen in known:   # words of one line lean on each other: together they count for less than their sum
            for c in _CLASSES:
                logs[c] += math.log((seen[c] + 0.5) / (self.classes[c] + 1)) / len(known) ** LEAN
        top = max(logs.values())
        odds = {c: math.exp(v - top) for c, v in logs.items()}
        return sum(odds[c] * _multiplier(c) for c in _CLASSES) / sum(odds.values())


def _multiplier(cls: str) -> float:
    return decay_policy.claim_multiplier(decay_policy.DecayClass(cls))


# --------------------------------------------------------------------------- a fact's claim


def _class_of(claim) -> str | None:
    cls = decay_policy.coerce(claim.decay_class)
    return cls.value if cls else None


def _claimed(facts: list[Fact], claims, names: frozenset[str]) -> list[str | None]:
    """The class of the claim each fact states: from one of its conversations, its object and its verb in the line."""
    by_episode = defaultdict(list)
    for claim in claims:
        cls = _class_of(claim)
        if cls is None:
            continue
        thing = frozenset(_words(str(claim.object or "").replace("-", " "))) - names
        verb = frozenset(_words(str(claim.predicate or "").replace("-", " ")))
        if thing and verb:
            for episode in claim.source_episodes or ():
                by_episode[str(episode)].append((thing, verb, cls))
    out: list[str | None] = []
    for fact in facts:
        words = frozenset(_words(fact.text, names)) if fact.sources else frozenset()
        best, found = 0.0, None
        for episode in sorted({s.split(" ", 1)[0] for s in fact.sources}):
            for thing, verb, cls in by_episode.get(episode, ()):
                if verb & words and len(thing & words) >= 0.75 * len(thing):
                    score = (len(thing & words) + len(verb & words)) / len(words | thing | verb)
                    if score > best:
                        best, found = score, cls
        out.append(found if best >= 0.25 else None)
    return out


def _type_of(entities: Path, page_id: str) -> str:
    """The type of a claim's other side, "" when it has no page. A pet is a person here: the memory keeps it as one."""
    from api.services import markdown_parser

    page = entities / f"{page_id}.md"
    if not re.fullmatch(r"[^/\\\0]{1,200}", page_id) or not page.is_file():
        return ""
    return str(markdown_parser.parse(page, ledger=False).frontmatter.get("type") or "")


def _once_is_enough(claim, *, person: bool, type_of) -> bool:
    """Who is who to them; and on a person's page, what is true for life of who, where or a plain value (a date). Not every
    evergreen claim: "built this", "saved that" are true for life too, and say little about who someone is."""
    if claim.object_kind == "literal":
        return person and _class_of(claim) == "evergreen"
    kind = type_of(str(claim.object or ""))
    return kind == "person" or (kind == "location" and person and _class_of(claim) == "evergreen")


def basics(facts: list[Fact], claims, names: frozenset[str], *, person: bool = False,
           type_of=lambda page_id: "") -> list[int]:
    """The line that says each lasting claim most plainly, the most heard first. The line need not come from one of the
    claim's conversations: the claim is where the memory joined every wording.

    A claim counts when two conversations or more said it, when the person marked it kept, or once where that is enough (:func:`_once_is_enough`;
    ``person``: this is a person's page; ``type_of``: the type of a page). Said once, the line's opening clause
    must be that statement and little else (:data:`PLAIN`), with no day in it: a mention of someone is not a fact about them."""
    held = [frozenset(w[:5] for w in _words(f.text, names)) for f in facts]
    lines = defaultdict(set)
    for i, fact in enumerate(facts):
        if not (is_moment(fact.text) or is_introduction(fact.text)):
            for word in held[i]:
                lines[word].add(i)
    out: list[int] = []
    heard = [(len(set(c.source_episodes or ())), c) for c in claims if _class_of(c) in ("evergreen", "durable")]
    for times, claim in sorted(heard, key=lambda h: (-h[0], str(h[1].id))):
        thing = {w[:5] for w in _words(str(claim.object or "").replace("-", " "))} - {n[:5] for n in names}
        verb = {w[:5] for w in _words(str(claim.predicate or "").replace("-", " "))}
        saying = set.intersection(*(lines[w] for w in thing)) if thing else set()
        saying = [i for i in saying if verb & held[i]]
        kept = claim.class_by == "user" and _class_of(claim) == "evergreen"   # the person's own keep (`fact_keep`)
        if times < 2 and not kept:
            clause = {i: _CLAUSE.split(facts[i].text, maxsplit=1)[0] for i in saying}
            opening = {i: set() if _NAMED_DAY.search(c) else {w[:5] for w in _words(c, names)} for i, c in clause.items()}
            saying = [i for i in saying if thing <= opening[i] and verb & opening[i]
                      and len((thing | verb) & opening[i]) >= PLAIN * len(opening[i])]
            if saying and not _once_is_enough(claim, person=person, type_of=type_of):   # last: it reads a page
                continue
        if saying:
            best = max(saying, key=lambda i: (len((thing | verb) & held[i]) / len(held[i]), (days_said(facts[i]) or [date.min])[-1], i))
            if best not in out:
                out.append(best)
    return out


def _teach(words: Words, facts: list[Fact], claimed: list[str | None], claims, names: frozenset[str]) -> None:
    for claim in claims:
        if cls := _class_of(claim):
            words.add(_marks(f"{claim.predicate} {claim.object}".replace("-", " "), names), cls)
    for fact, cls in zip(facts, claimed):
        if cls:
            words.add(_marks(fact.text, names), cls)


def _read(page: Path) -> tuple[dict, list[Fact], list]:
    """A page as it is on disk: its frontmatter, its whole list with source rows, its open claims."""
    from api.services import claims as claims_mod, markdown_parser

    parsed = markdown_parser.parse(page)
    facts = [e for e in facts_ledger._list(parsed.body)[2] if isinstance(e, Fact)]
    facts_ledger.with_sources(parsed.frontmatter, facts)
    return parsed.frontmatter, facts, [c for c in claims_mod.parse_claims(parsed.body) if c.valid_to is None]


def weigh(page, frontmatter: dict, body: str, facts: list[Fact]) -> dict:
    """What the memory's claims say about ``facts``, as :func:`stays_first` takes it: the pace each one ages at (1.0 for
    all when the claims carry too few classes to say) and the :func:`basics`."""
    from api.services import claims as claims_mod, page_relevance

    page = Path(page)
    names = names_of(frontmatter)
    own = {c.id: c for c in (_read(page)[2] if page.is_file() else [])}   # the write's body may carry only the newest
    own.update({c.id: c for c in claims_mod.parse_claims(body or "")})
    claims = [c for c in own.values() if c.valid_to is None]
    claimed = _claimed(facts, claims, names)
    words = Words()
    _teach(words, facts, claimed, claims, names)
    owner = page_relevance._owner_id(page.parent.parent)
    owner_page = page.parent / f"{owner}.md" if owner else None
    if owner_page is not None and owner_page != page and owner_page.is_file():
        fm, owner_facts, owner_claims = _read(owner_page)
        theirs = names_of(fm)
        _teach(words, owner_facts, _claimed(owner_facts, owner_claims, theirs), owner_claims, theirs)
    first = basics(facts, claims, names, person=frontmatter.get("type") == "person",
                   type_of=cache(lambda page_id: _type_of(page.parent, page_id)))
    if sum(words.classes.values()) < CLASSED_MIN:
        return {"paces": [1.0] * len(facts), "basics": first, "names": names}
    out = []
    for fact, cls in zip(facts, claimed):
        pace = max(words.pace(_marks(fact.text, names)), _multiplier("durable"))   # a guess: never true for life
        out.append((pace + 2 * _multiplier(cls)) / 3 if cls else pace)
    return {"paces": out, "basics": first, "names": names}


# --------------------------------------------------------------------------- near-copies


def _groups(texts: dict[int, str], newest_first: list[int], names: frozenset[str]
            ) -> tuple[dict[int, list[int]], dict[int, str]]:
    """``{the newest line: every line that says almost the same, itself first}`` and what each such line is about. Each line joins one group: that of a newer
    line it shares :data:`SAME` of the shorter one's words with, or whose opening clause is about the same thing."""
    words = {i: frozenset(w[:5] for w in _words(t, names) if w not in fact_policy._STATUS) for i, t in texts.items()}
    common = Counter(w for ws in words.values() for w in ws)
    holds, rare = defaultdict(list), defaultdict(list)   # word -> the groups' lines that hold it / that are found by it
    heads: dict[frozenset, int] = {}
    groups: dict[int, list[int]] = {}
    for i in newest_first:
        mine = words[i]
        clause = [w[:3] for w in _words(_CLAUSE.split(texts[i], maxsplit=1)[0], names) if w not in fact_policy._STATUS]
        head = frozenset(clause[:2]) if 2 <= len(clause) <= CLAUSE_WORDS else None
        found = heads.get(head) if head else None
        # A shorter line sharing SAME of its words shares one of its rarest: only those are looked up.
        keys = sorted(mine, key=lambda w: (common[w], w))[:len(mine) - math.ceil(SAME * len(mine)) + 1]
        if found is None and len(mine) > 1:
            near = {j for w in keys for j in holds[w]} | {j for w in mine for j in rare[w]}
            shared = [(len(mine & words[j]), -j, j) for j in near]
            found = max(((n, k, j) for n, k, j in shared if n > 1 and n >= SAME * min(len(mine), len(words[j]))),
                        default=(0, 0, None))[2]
        if found is not None:
            groups[found].append(i)
            continue
        groups[i] = [i]
        if head:
            heads[head] = i
        for w in mine:
            holds[w].append(i)
        for w in keys:
            rare[w].append(i)
    return groups, {i: max(words[i], key=lambda w: (common[w], w), default="") for i in groups}


# --------------------------------------------------------------------------- the order


def _parse_day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def days_said(fact: Fact) -> list[date]:
    found = {m.group(1) for s in fact.sources if (m := _EPISODE_DAY.search(s.split(" ", 1)[0]))}
    return sorted(d for d in map(_parse_day, found) if d)


def _before(day: date) -> date:
    return day - timedelta(days=UNKNOWN_DAYS) if day.toordinal() > UNKNOWN_DAYS else date.min


def stays_first(facts: list[Fact], *, paces: list[float] | None = None, basics: list[int] | tuple = (),
                names: frozenset[str] = frozenset(), today: date | None = None) -> list[int]:
    """The indexes of ``facts``, what matters most now first (the module says how); among equals the later on the page."""
    today = today or date.today()
    days: list[date] = []
    carried = date.min
    for fact in facts:
        said = days_said(fact)
        named = [d for d in map(_parse_day, _DAY.findall(fact.text)) if d]
        if said:
            day = carried = said[-1]
        else:
            day = max((d for d in named if d < today), default=None) or _before(carried)
        days.append(max([day, *(d for d in named if d >= today)]))

    last = {i for i, f in enumerate(facts) if is_moment(f.text) or is_introduction(f.text)}
    texts = {i: f.text for i, f in enumerate(facts) if i not in last}
    groups, about = _groups(texts, sorted(texts, key=lambda i: (days[i], i), reverse=True), names)

    def age(i: int, group: list[int]) -> float:
        weeks = len({d.isocalendar()[:2] for j in group for d in days_said(facts[j])})
        pace = sum(paces[j] for j in group) / len(group) if paces else 1.0
        return ((max(0, (today - days[i]).days) + FRESH_DAYS) * max(pace * pace, SLOWEST)
                * decay_policy.stability(max(1, weeks)))

    ranked, crowd = [], Counter()
    for old, i in sorted((age(i, group), -i) for i, group in groups.items()):
        ranked.append((0, old * (1 + crowd[about[-i]] / CROWD), i))
        crowd[about[-i]] += 1
    ranked += [(1, age(i, [i]), -i) for group in groups.values() for i in group[1:]]
    ranked += [(2, age(i, [i]), -i) for i in last]
    group_of = {j: i for i, group in groups.items() for j in group}
    first: dict[int, int] = {}   # one plain line a group; its near-copies, the newest too, go with the rest of them
    for i in basics:
        if i in group_of and len(first) < int(facts_ledger.SPILL_TO * BASICS_SHARE):
            first.setdefault(group_of[i], i)
    ranked = [(1 if place == 0 and -i in first else place, old, i) for place, old, i in ranked]
    kept = list(first.values())
    return kept + [-i for _place, _age, i in sorted(ranked) if -i not in set(kept)]
