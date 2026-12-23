"""Two full names that cannot be one person: the stop before any model is asked (G209, 2026-12-22).

An everyday Sleep joined "Vera Alsen" into "Teodor Alsen" (invented): a sister into her brother, who owns the memory. Stage 2
puts every two people who share a word to the name judge, a surname included; its prompt says a shared surname is not
enough, and it still said "same" in 6 of 9 runs, because the sister's own sentence was already on her brother's page. Her
job then stood on his page and ended his. Relatives share surnames, so what a name alone settles is settled here.

**Two people** (:func:`apart`): both names are full (two words or more) and

* no given name of one can be a given name of the other (:func:`could_be`), or
* each says which generation it is and they differ ("Jr" / "Sr", "II" / "III"), or
* both carry two surnames and only the last differs ("Lucía Ferrer Sanz" / "Lucía Ferrer Mora": cousins).

**Could be one name** (then the judge is asked, as before; nothing here ever joins two people): the same name, an initial
("V."), a short form ("Teo" / "Teodor"), the end of a longer one ("Beth" / "Elizabeth"), a typo, one sound spelt two ways
("Aleksandr" / "Alexander"), or two forms of one name no rule of letters can see ("Bill" / "William", "Paco" /
"Francisco", "Juan" / "John": :data:`_FORMS`). That table only ever opens the question. A form it lacks leaves two pages,
which a later conversation can still join; a wrong join mixes two lives on one page.

A name one side is also called counts as its given name ("William Novak", also "Bill"), so a name the person or the record
ties to someone is still weighed. Anything that is no full name (a handle,
one word, a title and a surname, a description, two scripts) stops nothing.
Pure: no file, no model, any language whose names are words.
"""
from __future__ import annotations

import functools
import re
from typing import Iterable

from api.services import text_fold

#: Words of a name that name nobody: the small words inside a surname, and a title in front.
_SMALL = frozenset("de del della di da das do dos du la las los el al bin ibn ben van von der den ter zu y e i and the".split())
#: Said in front of a surname in place of a given name ("Professor Rehn", "Coach Rehn", "Tante Rehn"): such a name says no
#: given name, so it tells nobody apart.
_TITLES = frozenset("""mr mrs ms miss mx mister dr doc doctor doctora doutor doutora docteur doktor dottore dottoressa prof
profe professor profesor profesora professora professeur professoressa professorin sir madam lady lord dame don dona donna sr sra srta
senor senora senorita senhor senhora seu herr frau mme mlle monsieur madame mademoiselle signor signora signorina mevrouw meneer pan
pani coach trainer entrenador entrenadora maestro maestra teacher judge justice jueza juez captain capitan sergeant officer
colonel general major lieutenant president presidente presidenta senator senador minister ministro ministra chancellor king queen
prince princess rey reina father padre pere pastor rabbi rabino imam sister brother fray sor uncle aunt auntie tio tia tante onkel oncle
zio zia grandma grandpa abuela abuelo oma opa nurse chef saint san santa st""".split())
#: Which of two people of one name: said after it. "Neto" and "Junior" count only at the end of three words or more.
_GENERATION = {"jr": "2", "jnr": "2", "junior": "2", "hijo": "2", "filho": "2", "fils": "2", "ii": "2", "2nd": "2",
               "sr": "1", "snr": "1", "senior": "1", "padre": "1", "pere": "1", "i": "1",
               "iii": "3", "3rd": "3", "neto": "3", "iv": "4", "4th": "4"}

#: Forms of one given name that share too few letters for a rule: nicknames, and the name in other languages. One name a line.
_FORMS = """
william bill billy will willy liam guillermo memo guille guillaume wilhelm willem guglielmo guilherme vilem
robert bob bobby rob robbie bert roberto rupert ruprecht
richard rick dick ricky rich ricardo riccardo
john jack johnny jon juan juanito juanjo juanma ivan jan johan johann johannes hans jean giovanni gianni joao ian sean evan jens janos yannis ioannis hannes vanya jovan
joseph joe joey jose pepe chepe giuseppe beppe peppe josef sepp jozef youssef yusuf ze zezinho
james jim jimmy jamie jaime diego santiago iago tiago thiago jacob jakob jacques giacomo jacopo jakub yago yakov
michael mike mick mickey misha mikhail miguel michel michele mihai mikael mikkel michal migue
francis frank francisco paco pancho curro kiko fran francesco franco francois franz frantisek chico franciszek quico cisco
edward ed eddie ted ned eduardo edu lalo edouard eduard edoardo edvard duarte
theodore ted teddy theo teodoro teo teodor fyodor fedor feodor
charles charlie chuck chas carlos carlo karl carl karel charly carlitos
henry harry hank enrique quique heinrich enrico henri henrique hendrik henrik heinz kike rico
anthony tony antonio toni antoine anton toño antonin tonio
thomas tom tommy tomas tommaso tomasz tomaz foma maso
peter pete pedro pierre piet pieter petr piotr pyotr petya pietro perico per
paul pablo paolo paulo pavel pawel paulus pasha pal
stephen steven steve stefan steph steff esteban stephan etienne stefano stephane estevao istvan stepan stevie
george jorge georg georges giorgio jurgen jorgen yuri georgi georgios juri jurij iouri jerzy jordi goran coque
alexander alex alejandro ale sasha sascha sandro xander alessandro alexandre aleksandr oleksandr iskander alec lex shura sacha jano alexandros
nicholas nick nico nicolas niccolo nikolai nikolaus klaus claus colin mikolaj nikola kolya nikos
andrew andy drew andres andre andreas andrea andrei andrzej andrej ondrej anders andriy
philip phil felipe pipe philippe filippo filip pip
matthew matt mateo matteo matthieu mathieu matthias matias mats mateus matej mateusz
lawrence larry lorenzo laurent lars lorenz laurie renzo vavrinec
louis lou luis luigi ludwig lewis lucho ludovic ludvig luiz lajos gigi
christopher chris cristobal christophe christoph kit cristoforo krzysztof tobal kris topher
leonard leo lenny leon leonardo leonid
samuel sam sammy samu
benjamin ben benji benny benjy benja
daniel dan danny dani danilo
david dave davy davide dawid
gregory greg gregorio goyo gregor grisha grigory
geoffrey jeffrey jeff geoff godofredo gottfried
gerald gerard jerry gerardo gerhard gert
albert al bert alberto beto berto albrecht adalberto
alfred alf fred alfredo freddy
frederick fred freddie federico fede friedrich fritz frederic fredrik federigo
raymond ray ramon moncho raimundo raimund
ronald ron ronnie ronaldo
vincent vince vicente vincenzo vinny chente vinzenz enzo
walter walt gualterio wally
zachary zach zack zacarias
joshua josh josue
jonathan jon jonny jonatan nathan
nathaniel nate nat natan
patrick pat paddy patricio patrizio pato rick padraig
raphael rafael rafa raffaele rafal
gabriel gabe gabi gabo gavriil
eugene gene eugenio evgeny yevgeny zhenya eugen
vladimir vova volodya volodymyr vlad wladimir waldemar
dmitry dima dimitri dmytro mitya demetrio dimitrios
sergei sergey serhiy sergio seryozha serge
ignacio nacho ignatius inigo ignatz nacio
jesus chucho chuy suso
manuel manny manolo manu emmanuel emanuele emanuel manel
rodrigo rodri rodrigue ruy roderick rorro
fernando fer nando ferdinand hernando hernan nano
javier javi xavier xavi saverio
gonzalo gonza gonzo chalo
sebastian seba bastian sebastien bastien sebas
guadalupe lupe lupita
muhammad mohammed mohamed mehmet mohammad mo ahmed hamid
abraham abe ibrahim avram
isaac ike itzhak ishaq
elizabeth liz beth betty lizzie eliza lisa elisa isabel isabella ella bella elisabeth elise betsy libby isa elsa lisbeth ilse elsbeth sissi lili isabelle chabela elizaveta liza
margaret maggie meg peggy greta margarita marguerite margherita margarete gretel rita gretchen margot marga daisy malgorzata margarida
mary maria marie majo marijo molly polly mia mimi maja masha marija mariya miriam maryam mariam maura moira mariette mitzi marika maricarmen
catherine katherine kate cathy kathy katie kit catalina caterina katharina katrin karin ekaterina katya karen kaja kathrin trina catarina cata kasia katarzyna kaitlyn kay
anne anna ann ana annie nancy hannah hanna anya anja annika anita annette nan nina anouk aneta chana ania
jane janet joan jean juana giovanna johanna joanna jeanne ivana jana janina gianna joana yana jeannette hanna jo ioanna
susan sue suzanne susana susie susanna zuzana suse suzy zsuzsanna
helen elena helena ellen nell lena eleanor nora elaine leni yelena lenka alena nelly eleonora leonor olena ilona hélène
sarah sara sally sadie zara saray
alice alicia alisa alix ali lici alina
christina christine tina chris cristina kristin kristina kirsten krystyna cris stina christa kersti
theresa teresa tess terry tere therese tessa maite resi terezinha
barbara barb babs barbora varvara basia barbie babette
dorothy dot dolly dorothea dora dorotea thea dorotka
frances fanny fran francesca francisca paquita franziska francoise franzi cesca
josephine jo josie josefina pepa josefa fina giuseppina josefine
patricia pat patty trish tricia patrizia paty
rebecca becky becca rebeca bekah rivka
victoria vicky tori vittoria viktoria vika vic
alexandra alex sandra sasha alejandra alessandra lexi sandy aleksandra ale xandra jandra
stephanie steph estefania stefanie stefania fanny stefi
jennifer jen jenny ginevra guinevere yeni
jessica jess jessie yessica
deborah deb debbie debora
veronica vero ronnie veronika nika veronique
gabriela gabriella gabi gaby gabrielle
lucy lucia luz lucie luzia lucila lucja lucinda chia
sophie sofia sophia sonia sonja sofie zofia sonya zosia
julia julie julieta giulia juliet yulia jules juliette giulietta
emily emilia emilie emmy milly emi em
natalia natalie natasha nat tasha nataliya natalya natalie
laura laurie lori laure lorena laurita
rose rosa rosie rosalia rosario charo roza rosita
pilar pili piluca
dolores lola lolita loli
concepcion concha conchita conchi
mercedes merche meche mechthild
consuelo chelo
ines agnes agnieszka inez agnese agnete nieves
beatrice beatriz bea trixie bice betty beatrix
martha marta marthe matha
charlotte lottie carlota carlotta charlie lotte
caroline carolina carrie caro karoline karolina line
valentina valentine vale tina
magdalena madeleine maddie magda lena madeline maddalena malena magdalene
eve eva ewa evita yeva
olga olya helga
tatiana tanya tania tatyana
daria dasha darya
"""


def _plain(word: str) -> str:
    """One spelling for the table: "Sofiia" / "Sofya" / "Sofia"."""
    return re.sub(r"(.)\1+", r"\1", word.replace("y", "i").replace("ph", "f"))


def _table() -> dict[str, frozenset[int]]:
    rows: dict[str, set[int]] = {}
    for n, line in enumerate(_FORMS.strip().splitlines()):
        for form in line.split():
            rows.setdefault(_plain(text_fold.fold(form)), set()).add(n)
    return {form: frozenset(lines) for form, lines in rows.items()}


_LINES = _table()

#: A short form is at most this share of the long one: over it, a name and its longer sibling ("Martin" / "Martina") are
#: two names (`inbox_catchup.nickname_pair`, where the ratio was measured).
MAX_SHORT = 0.6
MIN_SHORT = 2
#: A name inside the end of a longer one ("Nando" / "Fernando"): long enough to be no accident.
MIN_END = 4


def _script(word: str) -> str:
    import unicodedata

    return unicodedata.name(word[0], "?").split()[0] if word else ""


@functools.lru_cache(maxsize=65536)
def could_be(a: str, b: str) -> bool:
    """Could these two given names (folded words) be one person's? Leans to yes: a yes only asks the judge."""
    from api.services.entity_resolver import _edit_distance
    from api.services.person_duplicates import sound_key

    if a == b or _script(a) != _script(b):
        return True
    if min(len(a), len(b)) == 1:
        return a[0] == b[0]                      # an initial
    if _LINES.get(_plain(a), frozenset()) & _LINES.get(_plain(b), frozenset()):
        return True
    short, long_ = sorted((a, b), key=len)
    if len(a) == len(b) and a[:-1] == b[:-1] and {a[-1], b[-1]} == {"a", "o"}:
        return False                             # Mario / Maria: a brother and a sister
    if long_.startswith(short):                  # Teo / Teodor; never Martin / Martina, Victor / Victoria
        return len(short) >= MIN_SHORT and (len(short) <= MAX_SHORT * len(long_) or long_ == short + short[-1])
    if len(short) >= MIN_END and long_.endswith(short):
        return True
    if len(short) >= 4 and a[0] == b[0] and _edit_distance(a, b, 1) <= 1:
        return True                              # a typo
    if len(short) >= 6 and a[0] == b[0] and _edit_distance(a, b, 2) <= 2:
        return True
    key = sound_key(a)
    return len(key) >= 3 and key == sound_key(b)


class _Name:
    """A full name read as given names, the rest, and which generation it says."""

    __slots__ = ("words", "generation")

    def __init__(self, words: list[str], generation: str):
        self.words, self.generation = words, generation


@functools.lru_cache(maxsize=65536)
def _read(name: str) -> _Name | None:
    """``None`` for anything that is no full name: a handle, an address, one word, a digit."""
    text = re.sub(r"\([^)]*\)", " ", str(name or ""))
    if "," in text:                              # "Alsen, Vera"
        last, _, first = text.partition(",")
        if len(first.split()) and text_fold.fold(first).strip(" .") not in _GENERATION:
            text = f"{first} {last}"
    words, generation = [], ""
    for raw in text.replace(",", " ").split():
        word = re.sub(r"['’.\-]", "", text_fold.fold(raw))
        if not word:
            continue
        if words and word in _GENERATION and (len(words) >= 2 or word not in ("neto", "junior", "i")):
            generation = _GENERATION[word]
            continue
        if not word.isalpha():
            return None
        if word in _SMALL:
            continue
        if raw[0].lower() == raw[0] != raw[0].upper():
            return None                          # a description ("my old neighbour"), or a name typed carelessly
        if not words and word in _TITLES:
            continue
        words.append(word)
    return _Name(words, generation) if len(words) >= 2 else None


def _given(name: _Name) -> list[str]:
    """What may be a given name in it: every word but the last (a middle name people go by, two given names)."""
    return name.words[:-1]


def apart(a: str, b: str, a_also: Iterable[str] = (), b_also: Iterable[str] = ()) -> bool:
    """Do these two names name two people, whatever is known of them? ``*_also``: the other names each goes by."""
    x, y = _read(str(a or "")), _read(str(b or ""))
    if x is None or y is None:
        return False
    if x.generation and y.generation and x.generation != y.generation:
        return True
    if sorted(x.words) == sorted(y.words):
        return False                             # one name, its words in another order
    if (len(x.words) == len(y.words) >= 3 and x.words[:-1] == y.words[:-1]
            and not could_be(x.words[-1], y.words[-1])):
        return True                              # both say two surnames, and the second differs
    firsts_x, firsts_y = _firsts(x, a_also), _firsts(y, b_also)
    if any(could_be(f, g) for f in firsts_x for g in _given(y)) or any(could_be(g, f) for f in firsts_y for g in _given(x)):
        return False
    return not any(could_be(f, g) for f in firsts_x for g in firsts_y)


def _firsts(name: _Name, also: Iterable[str]) -> list[str]:
    """The name's first word, and that of every other name it goes by; a bare surname among those says nothing."""
    out = [name.words[0]]
    for other in also or ():
        full = _read(str(other))
        words = full.words if full else [re.sub(r"['’.\-]", "", w) for w in text_fold.fold(str(other)).split()]
        if len(words) >= 1 and words[0].isalpha() and (full or (len(words) == 1 and words[0] not in name.words[1:])):
            out.append(words[0])
    return out
