"""Is the name a person's words give a person's, or a company's, a product's, a place's? (2026-12-21, no model.)

A question that asks for somebody's name (``asks: name``) was answered with the name of the company the person works for:
the words named it "(<Company> Suite, a construction-company SaaS with …)", and the client's page took it as a title. Two
signs say a name is a thing's, and either keeps the question open (the type follows the evidence, never the question):

* **the words themselves** (:func:`said_to_be_a_thing`): what stands beside the name says what it is ("Alphaworks, a
  startup", "a company called Alphaworks", "Alphaworks Ltd");
* **the record** (:func:`held_as_a_thing`): a page of another kind already goes by exactly that name, unless the words
  say it is somebody's name ("her name is Sofia", with a project called Sofia on the record).

A miss leaves the question to the person, who can still type any name: this holds only what Sleep or an agent takes from
their words, never the person's own answer in the app."""
from __future__ import annotations

import re
from pathlib import Path

from api.services.text_fold import fold

#: What a thing is, as the last word of the phrase that describes it ("a construction-company SaaS", never "a company
#: director"). A word that may also be somebody ("a model", "an agent", "a host") is not here.
_THINGS = frozenset("""company startup business firm corporation agency consultancy studio brand saas software app application
platform product tool service suite system website site project programme program marketplace bank university school college
institute hospital clinic restaurant cafe bar store shop hotel organisation organization foundation nonprofit association
charity team department city town village country
empresa compania negocio agencia consultora marca aplicacion plataforma producto herramienta servicio sistema proyecto programa
banco universidad escuela colegio instituto clinica restaurante tienda organizacion fundacion asociacion equipo departamento
ciudad pueblo pais""".split())
_LEGAL = r"(?:inc|llc|ltd|limited|gmbh|corp|corporation|plc|pty|b\.?v|s\.?l|s\.?a|s\.?r\.?l)\b"
_ARTICLE = r"(?:an?|the|this|our|my|your|their|his|her|una?|el|la|los|las|esta|este|nuestra|nuestro|mi|su)"
#: Where the phrase that says what it is stops and what it does begins.
_CUT = re.compile(r"\b(?:with|that|which|who|whose|for|where|from|based|building|making|called|named|and|has|is|in|at|of|to|by|"
                  r"con|que|para|de|del|donde|llamada|llamado|y|en|es)\b")
_NAMED = re.compile(r"(?:\bname(?:['’]s|\s+is|\s+was)|\bnombre\s+es|\bse\s+llama)\s+\Z")
#: Page types whose name says nothing about who somebody is: a saved page's title, a person.
_NOT_A_THING = frozenset({"person", "media"})


def _ends_in_a_thing(phrase: str) -> bool:
    words = re.findall(r"[^\W_]+", _CUT.split(phrase, maxsplit=1)[0])
    return bool(words) and words[-1] in _THINGS


def _places(name: str, text: str):
    words = fold(name).split()
    if not words:
        return []
    return list(re.finditer(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words) + r"(?!\w)", text))


def said_to_be_a_thing(name: str, quote: str) -> bool:
    """Do these words say that ``name`` is a company, a product, a place… and not somebody?"""
    text = fold(quote)
    own = fold(name)
    for at in _places(name, text):
        before, after = text[:at.start()], text[at.end():]
        if re.match(rf"\s*,?\s*{_LEGAL}", after):
            return True
        if hit := re.match(r"\s*\(([^)]*)", after):
            # "(Alphaworks Suite, a SaaS with …)": its own longer name, or a phrase with an article. A bare "(Alpha
            # Studio)" after somebody's name is where they are from.
            for part in re.split(r"[,;]", hit.group(1)):
                part = part.strip()
                if (own in part or re.match(rf"{_ARTICLE}\s", part)) and _ends_in_a_thing(part):
                    return True
        if hit := re.match(rf"\s*,\s*({_ARTICLE}\s[^,.;:!?()\n]+)", after):
            if _ends_in_a_thing(hit.group(1)):
                return True
        if hit := re.match(rf"\s+(?:is|was|es|era)\s+({_ARTICLE}\s[^,.;:!?()\n]+)", after):
            if _ends_in_a_thing(hit.group(1)):
                return True
        if hit := re.search(r"([^\W_]+)(?:\s+(?:is\s+)?(?:called|named)|\s+llamad[oa])?\s+\Z", before):
            if hit.group(1) in _THINGS:
                return True
    return False


def said_to_be_a_name(name: str, quote: str) -> bool:
    """"Her name is Sofia": the words say outright that it is somebody's name."""
    text = fold(quote)
    return any(_NAMED.search(text[:at.start()]) for at in _places(name, text))


def held_as_a_thing(memory_path, name: str) -> bool:
    """A page that is no person's goes by exactly this name, faded or not, and no person's page does."""
    from api.services import bank_index

    wanted, thing = " ".join(fold(name).split()), False
    if not wanted:
        return False
    for f in bank_index.files(Path(memory_path), "entities"):
        fm = f.frontmatter or {}
        if str(fm.get("status") or "") == "dropped":
            continue
        names = [fm.get("name"), *(fm.get("aliases") if isinstance(fm.get("aliases"), list) else [])]
        if wanted not in {" ".join(fold(n).split()) for n in names if isinstance(n, str)}:
            continue
        kind = str(fm.get("type") or "").strip().lower()
        if kind == "person":
            return False
        thing = thing or (bool(kind) and kind not in _NOT_A_THING)
    return thing


def names_a_thing(memory_path, name: str, quote: str) -> bool:
    """The one check a name taken from the person's words passes before it names anybody."""
    return said_to_be_a_thing(name, quote) or (held_as_a_thing(memory_path, name) and not said_to_be_a_name(name, quote))
