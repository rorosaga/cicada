"""Two proofs that two names are one person, read by code (`two_names`, G209, ruling 121).

*One personal account.* Both sides hold the same account as their own: a page as its own source or an ``@name`` of its own,
a held name as an ``@name``, in its own title ("Kit (kitmor9)"), or as the account of a post of its own whose line says so.
It counts only when the account is one person's: no company or thing holds it, everybody who holds it has a name that fits
the others, and it is made of the first name of one of the two ("lumenteam", "thorsenfamily" are not).

*The one other person.* One turn of the person's own says "<Full Name> and I ..." and then "<Short> and me ...": each names
the one other person beside the speaker. Whether the two sentences tell of one thing is the reader's to say, twice.

Neither is a join by itself: the main model reads both records twice and says one, or the pair is held.
"""
from __future__ import annotations

import re

from api.services import fact_sources, given_names, person_leads, person_photo, text_fold

_TITLED = re.compile(r"^(.+?)\s*\(\s*(@?[\w.-]{3,39})\s*\)\s*$")
#: What is left of an account's name once the person's is taken out, when it is not one person's.
_NOT_ONE = re.compile(r"(team|crew|squad|family|familia|fans?|news|club|studio|labs?|hq|official|shop|store|band|group|and)")
#: A line that says an account is this one's: "posts on X as kitmor9", "handle is kitmor9", "(handle kitmor9)".
_STATES = r"\b(?:as|handle|username|account)\b\W*(?:is\b|name\b|on\s+\w+\b)?\W*@?{h}(?![\w.-]*\w)"
MIN_FIRST = 3

_SPEAKER = r"(?:i|me|myself|yo|m[ií]|moi|je|ich|mich|io|eu|mim|jag|mig|jeg|meg|ik|mij)"
_AND = r"(?:and|&|\+|y|e|et|und|och|og|en)"


def _handle(text) -> str:
    return person_leads.handle_key(text)


def _reads_as_account(text) -> bool:
    """"@kit", "kitmor9" and "kit_m" do; a word that could be a name ("moreau") and a year do not."""
    text = str(text or "").strip()
    return person_leads.is_handle(text) and any(c.isalpha() for c in text) and (text.startswith("@") or bool(re.search(r"[\d_]", text)))


def _titled(name: str) -> tuple[str, str]:
    """``(the name, the account in its title)``: "Kit (kitmor9)" is Kit; "Kit" is Kit with none."""
    m = _TITLED.match(str(name or "").strip())
    if m and _reads_as_account(m.group(2)):
        return m.group(1).strip(), _handle(m.group(2))
    return str(name or "").strip(), ""


def plain_name(name: str) -> str:
    """A name without the account written in it: "Kit (kitmor9)" and "Kit Mor9" are "Kit"."""
    words = [w for w in _titled(name)[0].split() if not any(c.isdigit() for c in w)]
    return " ".join(words)


def accounts(t) -> frozenset[tuple[str, str]]:
    """``(site, handle)`` for each account on record as this side's OWN; the site is "" when only the handle was written."""
    out: set[tuple[str, str]] = set()
    if t.page:
        for source in fact_sources.as_sources((t.fm or {}).get("sources")):
            found = person_leads.profile_handle(source.get("ref"))
            predicate = str(source.get("predicate") or "").strip().lower()
            if (found is not None and not person_leads._is_post(source["ref"]) and not fact_sources.is_proposed(source)
                    and (not predicate or predicate in person_photo.PROFILE_PREDICATES)):
                out.add(found)
        gone = {found[1] for row in (t.fm or {}).get(fact_sources.REMOVED_KEY) or [] if isinstance(row, dict)
                and (found := person_leads.profile_handle(row.get("ref"))) is not None}
    else:
        gone = set()
        said = " \n".join(str(x or "") for x in (t.line.description, t.line.summary, *t.line.key_facts))
        for link in t.line.links or []:
            found = person_leads.profile_handle(link.get("url")) if isinstance(link, dict) else None
            if found is not None and (found[1] == _tight(t.name)
                                      or re.search(_STATES.format(h=re.escape(found[1])), said, re.IGNORECASE)):
                out.add(found)
    written = [_handle(n) for n in t.names[1:] if _reads_as_account(n)]
    if _titled(t.name)[1]:
        written.append(_titled(t.name)[1])
    known = {h for _s, h in out}
    out |= {("", h) for h in written if h not in known}
    return frozenset((s, h) for s, h in out if h not in gone)


def _tight(text: str) -> str:
    return re.sub(r"[\W_]+", "", text_fold.fold(str(text or "")))


def _first(name: str) -> str:
    words = [w for w in re.findall(r"[^\W\d_]+", text_fold.fold(plain_name(name))) if w not in given_names._TITLES]
    return words[0] if words else ""


def _is_personal(handle: str, names: list[str]) -> bool:
    """Is the account made of one of these people's first name, with nothing left that says a group?"""
    tight = _tight(handle)
    for name in names:
        first = _first(name)
        if len(first) >= MIN_FIRST and first in tight:
            rest = tight.replace(first, "", 1)
            for word in re.findall(r"[^\W\d_]+", text_fold.fold(plain_name(name)))[1:]:
                rest = rest.replace(word, "", 1)
            return _NOT_ONE.search(rest) is None
    return False


def clash(a, b) -> bool:
    """Each side has an account of its own on one site, and they are not the same one."""
    mine, theirs = accounts(a), accounts(b)
    for site in {s for s, _h in mine if s} & {s for s, _h in theirs if s}:
        if not {h for s, h in mine if s == site} & {h for s, h in theirs if s == site}:
            return True
    return False


def without(names: list[str], account: str) -> list[str]:
    """``names`` without the spellings of ``account`` ("@kitmor9 on X"); the title always stays."""
    handle = _handle(account.split(" ", 1)[0]) if account else ""
    return [n for i, n in enumerate(names) if not i or not handle or _handle(n) != handle]


class Accounts:
    """Who holds which account, over everything on record (built once a run)."""

    def __init__(self, things):
        self._by: dict[str, list] = {}
        for t in things:
            for handle in {h for _s, h in accounts(t)}:
                self._by.setdefault(handle, []).append(t)

    def beside(self, t) -> list:
        """Whoever else holds one of this one's accounts."""
        return list({o.id: o for _s, h in accounts(t) for o in self._by.get(h, ()) if o.id != t.id}.values())

    def shared(self, a, b, fits) -> str:
        """The account that is both sides' own and one person's, as ``x.com/kitmor9``, or "". ``fits(x, y)``: could the two
        names be one person's."""
        if not (a.person and b.person) or clash(a, b):
            return ""
        for site, handle in sorted(accounts(a), reverse=True):
            match = [s for s, h in accounts(b) if h == handle and (not s or not site or s == site)]
            if not match:
                continue
            holders = [t for t in self._by.get(handle, ()) if _tight(t.name) != _tight(handle)]
            names = [plain_name(t.name) for t in holders]
            if (all(t.person for t in self._by.get(handle, ())) and _is_personal(handle, [a.name, b.name])
                    and all(x == y or fits(x, y) for i, x in enumerate(names) for y in names[i + 1:])
                    and fits(plain_name(a.name), plain_name(b.name))):
                where = site or match[0]
                return f"@{handle}" + (f" on {'X' if where == 'x' else where.capitalize()}" if where else "")
        return ""


#: A full stop after a word of two letters or more ends a sentence when a capital follows ("of us. And"), a title's or a
#: short form's does not ("Dr. Moreau"); a blank line ends one, a single line break never does (a list of two is one breath).
_END = re.compile(r"\n\s*\n|(?<=[!?…])\s+|(?<=[^\W\d_]{2}[.])\s+(?=[\"'“‘¿¡(]?[^\W\d_a-zß-öø-ÿ])")
_SHORT_FORMS = given_names._TITLES | frozenset("vs eg ie etc no nr jr sr st al ca cf aka".split())


def breaths(text: str) -> list[str]:
    """The sentences of a turn, for "does one sentence hold both names"."""
    out: list[str] = []
    for piece in _END.split(str(text or "")):
        last = re.search(r"([^\W\d_]+)\.$", out[-1]) if out else None
        if last and text_fold.fold(last.group(1)) in _SHORT_FORMS:
            out[-1] += " " + piece
        elif piece.strip():
            out.append(piece.strip())
    return out


def beside_the_speaker(text: str, names: list[str]) -> bool:
    """Does the text say one of ``names`` and the speaker, just the two ("Kit and I", "yo y Kit")? "Tilda, Kit and I" and
    "Kit, Tilda and I" are three."""
    for name in sorted({str(n).strip() for n in names if len(str(n).strip()) > 1}, key=len, reverse=True):
        n = re.escape(name).replace(r"\ ", r"\s+")
        for m in re.finditer(rf"(?<!\w){n}\s+{_AND}\s+{_SPEAKER}(?!\w)|(?<!\w){_SPEAKER}\s+{_AND}\s+{n}(?!\w)", text, re.IGNORECASE):
            before, after = text[:m.start()].rstrip(" "), text[m.end():].lstrip(" ")
            if re.search(rf"(?:,|(?<!\w){_AND})$", before, re.IGNORECASE) or re.match(rf"(?:,?\s*{_AND}\s+[^\W\d_a-z]|,\s*[^\W\d_a-z])", after):
                continue
            return True
    return False
