"""What in a conversation is likely a credential, a card, a bank account, an ID number or a recovery phrase (G235, owner 2026-11-04).

`episode_scrub` replaces known secret SHAPES before anything is stored; it is permanent, so it only takes what cannot be
anything else ("false negatives over lost words", #502). Ordinary wording gets past it: "my password is <short>" reaches
the bank and then whichever engine Sleep runs on. This module finds that wording so the person can be told. It changes
nothing: it answers offsets (:class:`Hit`), never the words. Pure and engine-free: no model reads text to decide whether
a model may read it.

**Crying wolf is the design risk.** "password" as a word is everywhere in anyone's coding sessions, so each kind rests on
something a sentence about passwords does not have:

* ``card``: the number's own checksum (Luhn) and issuer range, written the way a card is written or beside a card word.
* ``bank``: an IBAN's mod-97 and its country's length, a CLABE's check digit, or an account number announced as one.
* ``id``: a named national ID beside a value that has the ID's form; a US SSN or Spanish DNI needs the word too.
* ``key``: vendor prefixes (the ones `episode_scrub` also knows, for a body older than it, plus ones it does not), a
  whole PEM block, a password inside a connection URL, and an UPPER_CASE_SECRET=value line the person pasted.
* ``password``: a statement that gives one. The word alone never counts: the value must be a single token that reads
  like a password and unlike a property of passwords, code, a placeholder or a test fixture (:func:`_password_value`).
* ``seed``: a wallet's recovery phrase, twelve or more words in a row from one BIP-39 list (English or Spanish), across
  lines when numbered. Sure when its checksum holds or a recovery word stands beside it (:func:`_seeds`).

**Who said it matters** (:class:`Context`). A person's line, or a chat member's, is read for every kind. An agent's reply
(the bulk of every coding session) is read only for validated numbers and vendor shapes, plus "your password is <strong
value>"; a harness session's person turns need "my"/"mi", a named system ("the wifi password is"), a login beside it ("log in
as <name>, password <value>", `typed_login`) or a value that looks random by itself; a line inside a code fence is read only
for the shapes. What a person answers an agent that asked for a password, alone on its line, is one. A saved page, a feed item and a media line are someone else's public words: never read; the person's own section of one
(``evidence.PERSON_SECTIONS``) is theirs and is.

**Not detected, on purpose:** medical and legal details. They have no shape, they are what a life is made of, and a
person telling an agent about a diagnosis is the record working; every health conversation would be an alarm. Also not
detected: one-time codes and PINs (`episode_scrub` already takes them, and they expire).

A :class:`Hit` holds offsets and a kind. Nothing here returns, logs or hashes a value: a hash of a short password is the
password, to anyone with a wordlist."""
from __future__ import annotations

import functools
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from api.services import authorship, episode_scrub, evidence, typed_login

PASSWORD, KEY, CARD, BANK, ID, SEED = "password", "key", "card", "bank", "id", "seed"
#: The order a row names them in. Telemetry and the wire carry these enums, never a value.
KINDS: tuple[str, ...] = (PASSWORD, KEY, CARD, BANK, ID, SEED)

#: One typed mark per kind, in what an engine reads when a confident hit is held back (:func:`held_text`) and in a body
#: after the person removed it. Neither ever carries anything of the value.
HELD_MARK = "[held back: {kind}]"
REMOVED_MARK = "[removed: {kind}]"


@dataclass(frozen=True)
class Hit:
    """A likely value: where it is, what kind, and how sure. Never the value.

    ``sure`` decides whether an engine reads it (ruling 60): a confident hit is held back, an unsure one only reported.
    Confident: a number that passed its own checksum, a vendor shape, a value in a connection URL or a secret's env line,
    a statement giving a password that reads like one. Unsure: a password of letters only, or of digits only that no one
    claimed; an account or ID number announced in words with nothing to check it against."""
    kind: str
    start: int
    end: int
    sure: bool = True


@dataclass(frozen=True)
class Context:
    """How a line is read. ``speaker``: ``person`` (the person or a chat member), ``agent``, or ``skip``."""
    speaker: str = "person"
    harness: bool = False
    fenced: bool = False


# ---- password ------------------------------------------------------------------------------------------------------

# The word for a password, per language. "clave" is also Spanish for "key" in every sense ("la clave es ser constante"),
# "contra" Spanish for "against", and "pass" an English word: WEAK, needing a value with a digit whatever else the
# sentence says ("contra" a named system too).
_STRONG_WORD = (r"passwords?|passphrase|passcode|pwd|contrase[nñ]as?|senha|mot de passe|passwort|kennwort")
_WEAK_WORD = r"clave|contra|pass|pw"
_WORD = rf"(?:{_STRONG_WORD}|{_WEAK_WORD})"
#: "my"/"mi": a statement about the speaker's own password.
_MINE = r"my|our|mi|mis|nuestra|nuestro|minha|nossa|mon|ma|mein|meine"
_YOURS = r"your|tu|su|sua|tua|votre|dein|deine|ihr"
#: Things a real password belongs to. "the wifi password is x" is a statement even in a coding session.
_SYSTEM = (r"wi-?fi|router|network|sudo|root|ssh|server|vpn|email|e-?mail|gmail|icloud|bank|banco|login|laptop|phone|"
           r"mac|computer|netflix|hbo|disney|spotify|amazon|account|cuenta|correo|red|internet|cajero|tel[eé]fono|"
           r"computadora|ordenador|celular|m[oó]vil|casa|home|office|oficina")
_LINK = (r"(?:\s(?:is going to be|is|was|would be|will be|es|era|ser[ií]a|sera|será|va a ser|[eé]|est|ist|lautet)\b\s*:?"
         r"|'s\b|\s*(?:=|:|->))")
# "<qualifier> <word> [for/de <thing>] <link> <value>": the qualifier is optional, read by the caller.
_STATEMENT_RE = re.compile(
    rf"(?P<before>\b(?:{_MINE}|{_YOURS}|the|la|el|a|o|le|das|die|new|nueva|nuevo)\b(?:\s+[\w-]+){{0,3}}?\s+)?"
    rf"(?P<word>\b{_WORD}\b)"
    rf"(?P<of>\s+(?:for|to|of|de|del|da|do|para|von|f[uü]r|on|en)(?:\s+[\w.-]+){{1,4}}?)?"
    rf"(?P<system>\s+[\w-]+)??"
    rf"(?P<link>{_LINK})\s*"
    rf"(?P<rest>\S.*)", re.IGNORECASE)

#: A line that gives a login: "user: x / password: y", "contraseña: y".
_LABEL_RE = re.compile(rf"(?:^|[\s/|,;(])(?P<word>{_WORD})\s*[:=]\s*(?P<rest>\S.*)", re.IGNORECASE)

_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "«": "»"}
_TRAIL = ".,;:!?)]}>…"

#: What follows "password is" when it is a property of the password, in the languages above. Only a letters-only value
#: from a person's "my password is <word>." needs this: a value with a digit never reads as one of these.
_NOT_A_VALUE = frozenset("""
    a an the this that it its my your our his her their not no none null nil empty blank missing required optional
    needed necessary incorrect wrong invalid correct right valid good bad weak strong long short simple easy hard
    difficult complex complicated secure insecure safe unsafe stored saved hashed encrypted salted set reset changed
    updated expired stolen leaked hacked compromised rejected accepted protected shared known unknown new old same
    different random generated autogenerated manual temporary temp default ok okay fine great terrible awful horrible
    stupid dumb silly ridiculous too very so really also still always never just only now here there what which where
    how why when because and or but if then on in at to for of from with by as is was be being been true false yes
    case sensitive already actually probably here's literally basically something anything nothing everything
    requerida requerido obligatoria obligatorio necesaria necesario incorrecta incorrecto mala malo buena bueno correcta
    correcto valida valido válida válido inválida inválido segura seguro insegura inseguro debil débil fuerte larga
    largo corta corto facil fácil dificil difícil simple compleja complejo guardada guardado cifrada cifrado encriptada
    encriptado cambiada cambiado nueva nuevo vieja viejo misma mismo otra otro distinta distinto vacia vacía vacio vacío
    temporal aleatoria aleatorio robada robado expirada expirado caducada caducado una un la el lo mi tu su muy
    demasiado tan siempre nunca solo sólo aqui aquí alli allí que qué cual cuál donde dónde como cómo porque cuando
    sí si no ya tambien también algo nada todo
    latest greatest longest shortest strongest weakest bypassed passing passed tested tokenized mocked secretly
    fraca forte errada certa segura vazia nova velha mesma faible forte fausse vide nouvelle falsch richtig leer neu
""".split())

#: Code words a value can be without being a value.
_CODE_VALUE = frozenset("""
    string str text varchar char int integer bool boolean bytes byte object dict list any type hash bcrypt argon2 sha256
    md5 undefined nil none null true false self this required optional env input field value values form param params
    arg args user username name email login auth credentials creds config settings prompt stdin getpass mask
""".split())

#: A key's value, by what it contains: ``sk-test-…``, ``your_api_key_here``. A miss is the cheap side of this. A stated
#: password has its own, whole-value check (:func:`_placeholder_password`): people put these words in real ones.
_PLACEHOLDER_RE = re.compile(
    r"pass(?:word)?|passw0rd|p@ss|secret|changeme|change[_-]?me|example|sample|dummy|fake|test|demo|foo|bar\b|baz|^admin\d{0,4}$|"
    r"your|my[_-]|xxx|\*\*\*|•|hunter|letmein|qwerty|123456|abc123|abcd|asdf|redacted|\[|placeholder|contrase|clave|"
    r"token|mock|stub|fixture|tu[_-]|mi[_-]|abcdef|zyxwvu|12345", re.IGNORECASE)

_PLACEHOLDER_FILLER = r"your|my|mi|tu|su|the|some|super|new|old|nueva|nuevo"
_PLACEHOLDER_WORD = (
    r"pass|passwd|password|passphrase|passcode|passw0rd|pa55w[o0]rd|p@ss|p@ssw[o0]rd|pwd|secret|secreta|secreto|changeme|"
    r"change[_-]?me|example|sample|dummy|fake|test|testing|only|demo|foo|bar|baz|admin|root|user|username|login|hunter|"
    r"letmein|qwerty|qwertyuiop|asdf|asdfgh|asdfghjkl|abc|abcd|abcde|abcdef|abcdefg|zyxwvu|redacted|placeholder|"
    r"contrase[nñ]a|clave|senha|passwort|token|mock|stub|fixture|key|value")
_COUNTING = "|".join("1234567890"[:n] for n in range(10, 4, -1))
#: The whole value is a placeholder: ``password123``, ``your-password-here``, ``test_secret``, ``xxxxx``, ``hunter2``.
#: Only a counting or one-digit suffix: ``Clave2024`` and ``Hunter2947`` are someone's own.
_PLACEHOLDER_VALUE_RE = re.compile(
    rf"(?:(?:{_PLACEHOLDER_FILLER})[_-]?)*(?:(?:{_PLACEHOLDER_WORD})[_-]?)+(?:here|aqu[ií])?(?:[_-]?(?:{_COUNTING}|1234?|0?\d))?"
    rf"|{_COUNTING}|admin\d{{0,4}}|x{{3,}}(?:[_-]x{{3,}})*\d*", re.IGNORECASE)
#: Masked, wherever in the value it stands.
_MASKED_RE = re.compile(r"\*\*\*|•")
#: A harness session's person line that is plainly about logging in somewhere.
_SHELL_RE = re.compile(r"\b(?:ssh|sudo)\b", re.IGNORECASE)
_WEAK = frozenset({"clave", "contra", "pass", "pw"})
#: "I changed my password to <value>", "cambié mi contraseña a <value>".
_CHANGED_RE = re.compile(
    rf"\b(?:chang(?:ed|ing)|updated?|reset|set|cambi[eé]|actualic[eé]|puse)\s+(?:{_MINE}|the|la|el)\s+"
    rf"(?:[\w-]+\s+)?(?P<word>{_WORD})\s+(?:to|a|as|como)\s+(?P<rest>\S.*)", re.IGNORECASE)
#: "login <handle>, password <value>": a login spelled out, with no "is".
_LOGIN_RE = re.compile(
    rf"\b(?:login|user(?:name)?|usuario)\b.{{1,40}}?\b(?P<word>{_WORD})\s+(?P<rest>\S.*)", re.IGNORECASE)
#: A date is a date, whatever word stands before it ("pw: 2024-11-01", "checking account 2024-11-04").
_DATE_RE = re.compile(r"^(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})$")
#: Where a password is kept, not what it is: "my password is Bitwarden", "my password is 1Password".
_PASSWORD_MANAGERS = frozenset({"bitwarden", "1password", "lastpass", "dashlane", "keychain", "nordpass", "keepass",
                                "protonpass", "enpass"})
#: What may stand right before a bare "pass" or "pw" and still mean a password. Anything else makes it another kind of
#: pass: a season pass, a mountain pass, a boarding pass.
_PASS_MAY_FOLLOW = rf"(?:{_MINE}|{_YOURS}|{_SYSTEM}|the|la|el|a|o|le|das|die|new|old|current|nueva|nuevo|vieja|viejo|actual|y|and|or|o)"
_CODE_CHARS_RE = re.compile(r"[(){}<>\[\]$%\\|;,^]|=>|->|::|\.\.|^[.\-/~@]|/.*/|\.(?:py|js|ts|md|env|json|ya?ml|txt|sh|swift|html?|com|org|net)$",
                            re.IGNORECASE)
_IDENTIFIER_RE = re.compile(r"^[a-z]+(?:[A-Z][a-z]+)+$|^[A-Z][a-z]+(?:[A-Z][a-z]+)+$|^[A-Za-z]+_[A-Za-z_]+$|^[A-Z_]+$|^[a-z]+\.[a-z_.]+$")
_CODE_LINE_RE = typed_login.CODE_LINE_RE


def _placeholder_password(value: str) -> bool:
    return _MASKED_RE.search(value) is not None or _PLACEHOLDER_VALUE_RE.fullmatch(value) is not None


def _mixed(value: str) -> bool:
    """Letters with a digit or a symbol: a value a closing ``!`` can belong to. A word or a number said loudly is that word."""
    return any(c.isalpha() for c in value) and not all(c.isalpha() for c in value)


def _closing_bang(rest: str, end: int) -> int:
    """``end``, past a ``!`` that closes a mixed value with no space after it. "Zanate2-Xq7!" is all value; "Clave2024! Thanks"
    may be a sentence's end, and by value both are found either way (:func:`_pattern`). A full stop is never a value's."""
    stop = end
    while rest[stop:stop + 1] == "!":
        stop += 1
    return stop if stop > end and not rest[stop:stop + 1].isspace() and _mixed(rest[:end]) else end


def _value_after(rest: str) -> tuple[int, int, bool] | None:
    """``(start, end, quoted)`` of the value opening ``rest``, or ``None``."""
    if not rest:
        return None
    close = _QUOTES.get(rest[0])
    if close:
        end = rest.find(close, 1)
        if end <= 1:
            return None
        return 1, end, True
    m = re.match(r"\S+", rest)
    if not m:
        return None
    end = m.end()
    while end > 0 and rest[end - 1] in _TRAIL:
        end -= 1
    return (0, _closing_bang(rest, end), False) if end else None


def _password_value(value: str, *, quoted: bool, mine: bool, weak: bool, ends: bool, agent: bool) -> bool:
    """Does this read as a password rather than a property of one, code, a placeholder or a test fixture?"""
    value = value.rstrip("!") or value  # judged without what closes it: ``API_KEY!`` is still a name
    if not 4 <= len(value) <= 64 or _DATE_RE.match(value) or value.casefold() in _PASSWORD_MANAGERS:
        return False
    if quoted and any(c.isspace() for c in value) and len(value.split()) > 5:
        return False  # a sentence in quotes
    if _CODE_CHARS_RE.search(value) or value.casefold() in _CODE_VALUE or _placeholder_password(value):
        return False
    if _IDENTIFIER_RE.match(value) and not any(c.isdigit() for c in value):
        return False
    has_digit = any(c.isdigit() for c in value)
    has_alpha = any(c.isalpha() for c in value)
    if agent:
        return has_digit and has_alpha  # an agent's "your password is …": only a value no sentence could be
    if weak:
        return has_digit and not _year(value)   # "la clave es ser constante", "the pass is valid", "la clave es 2024"
    if has_digit or quoted:
        if value.isdigit():
            return len(value) >= 4 and not _year(value) and (mine or quoted)
        return True
    if any(not c.isalnum() for c in value) and has_alpha and value.casefold() != value.upper().casefold():
        return True                     # "blue-Moon!"
    # Letters only: "my password is sunshine." A statement of one's own, whole to the end of the sentence, and not a
    # word that describes passwords. The open class of adjectives is the risk; it needs "my" and the sentence's end.
    return mine and ends and value.casefold() not in _NOT_A_VALUE


def _sure_password(value: str, *, claimed: bool, weak: bool) -> bool:
    """Letters and digits together are a password however it is said; digits alone only when someone's or something's;
    letters alone never (it may be a word). A weak word ("clave", "pass") is claimed only by the system it belongs to: "mi
    clave es gpt-4o" is a word about a model as often as a login."""
    digits, letters = any(c.isdigit() for c in value), any(c.isalpha() for c in value)
    if weak and not claimed:
        return False
    if digits and letters:
        return True
    if digits:
        return claimed
    return any(not c.isalnum() and not c.isspace() for c in value)


def _year(value: str) -> bool:
    return len(value) == 4 and value[:2] in ("19", "20")


def _ends_sentence(rest: str, end: int) -> bool:
    tail = rest[end:].lstrip(_TRAIL + "\"'`”’»")
    return not tail.strip() or bool(re.match(r"\s*(?:[.!?…]|$)", rest[end:]))


def _another_pass(line: str, start: int, word: str) -> bool:
    """A bare "pass" or "pw" right after a noun that is not a system: a season pass, a mountain pass, a boarding pass."""
    if word not in ("pass", "pw"):
        return False
    before = re.search(r"([\w-]+)\s+$", line[:start])
    return before is not None and re.fullmatch(_PASS_MAY_FOLLOW, before.group(1), re.IGNORECASE) is None


def _passwords(line: str, base: int, ctx: Context) -> Iterable[Hit]:
    agent = ctx.speaker == "agent"
    for m in _STATEMENT_RE.finditer(line):
        before = (m.group("before") or "").strip().casefold()
        word = m.group("word").casefold()
        weak = word in _WEAK
        if _another_pass(line, m.start("word"), word):
            continue
        if m.start("word") and re.search(r"(?:palabra|frase|llave|primary|foreign)\s+$", line[:m.start("word")], re.I):
            continue                    # "palabra clave: …" is a keyword, "clave primaria" sits on the other side
        first = before.split()[0] if before else ""
        mine = bool(re.fullmatch(_MINE, first, re.IGNORECASE)) if first else False
        yours = bool(re.fullmatch(_YOURS, first, re.IGNORECASE)) if first else False
        about = f"{before} {m.group('of') or ''} {m.group('system') or ''}"
        system = bool(re.search(rf"\b(?:{_SYSTEM})\b", about, re.IGNORECASE))
        if word == "contra" and not system:
            continue                    # "contra" is "against" unless it belongs to something
        link = m.group("link").casefold().strip(": ") or ":"
        if m.group("word")[-1:].casefold() == "s" and word not in ("pass", "contraseñas"):
            continue  # "passwords: …" heads a list, "passwords is" is not a sentence
        if agent and not (yours and link in ("is", ":", "es")):
            continue
        if not agent and not ctx.harness and link in ("=", ":", "->") and not (mine or system) and _CODE_LINE_RE.search(line):
            continue
        got = _value_after(m.group("rest"))
        if got is None:
            continue
        start, end, quoted = got
        if quoted and link == "=":
            continue  # password = "x" is how code writes it
        value = m.group("rest")[start:end]
        if ctx.harness and not agent and not (mine or system or _SHELL_RE.search(line)) and (
                link in ("=", "->") or not typed_login.random_like(value)):
            continue
        ends = _ends_sentence(m.group("rest"), end)
        if not _password_value(value, quoted=quoted, mine=mine or yours, weak=weak, ends=ends, agent=agent):
            continue
        if not (mine or yours or system) and typed_login.software(value):
            continue                    # "the password column is varchar255"
        at = m.start("rest") + start
        yield Hit(PASSWORD, base + at, base + at + len(value), _sure_password(value, claimed=system if weak else mine or yours or system, weak=weak))
    if agent or _CODE_LINE_RE.search(line):
        return
    for rx in (_CHANGED_RE, _LOGIN_RE):
        for m in rx.finditer(line):
            got = _value_after(m.group("rest"))
            if got is None:
                continue
            start, end, quoted = got
            value = m.group("rest")[start:end]
            # A value with no "is" in front of it has to read as a password on its own: letters and digits together.
            if (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)
                    and _password_value(value, quoted=quoted, mine=True, weak=False, ends=False, agent=False)
                    and not typed_login.software(value)):
                at = m.start("rest") + start
                yield Hit(PASSWORD, base + at, base + at + len(value))
    if ctx.harness:
        return
    for m in _LABEL_RE.finditer(line):
        word = m.group("word").casefold()
        got = _value_after(m.group("rest"))
        if got is None:
            continue
        start, end, quoted = got
        value = m.group("rest")[start:end]
        if quoted:
            continue  # password="x" is how code writes it; a person's note does not quote its own login
        if _another_pass(line, m.start("word"), word):
            continue
        if m.start("word") and re.search(r"(?:palabra|frase|llave|primary|foreign)\s+$", line[:m.start("word")], re.I):
            continue
        if not _password_value(value, quoted=False, mine=False, weak=word in _WEAK, ends=False, agent=False):
            continue
        if typed_login.software(value):
            continue
        at = m.start("rest") + start
        yield Hit(PASSWORD, base + at, base + at + len(value), _sure_password(value, claimed=False, weak=word in _WEAK))


#: After "password", beside a login, still not one: "log in with <email> and password reset".
_NOT_TYPED = frozenset("""
    reset resets page field fields form rule rules manager managers policy prompt again please later first login twice instead
    there lost auth authentication protected hashing below above next flow button link email screen change recovery login today
    tomorrow otra vez luego después despues mañana correo página pagina campo formulario juntos
""".split())
#: An agent asking for one. What the person answers, alone on its line, is it.
_ASKS_RE = re.compile(rf"\b(?:{_STRONG_WORD}|clave)\b[^\n]*\?|\b(?:what|enter|provide|send|share|need|give|type|paste|tell|cu[aá]l|dame|"
                      rf"p[aá]same|necesito|escribe|env[ií]ame|ingresa)\b[^\n]*\b(?:{_STRONG_WORD}|clave)\b", re.IGNORECASE)
_ANSWER_RE = re.compile(r"^\s*(?:(?:it'?s|sure|ok|yes|es|s[ií]|claro)[,:]?\s+){0,2}(?P<value>\S{6,64})\s*$", re.IGNORECASE)


def _typed(line: str, base: int, ctx: Context, above: Iterable[str]) -> Iterable[Hit]:
    """A login handed over ("log in as <name>, password <value>"), by the grammar capture also reads (`typed_login`). In a
    coding session too: what stands beside the value is the claim a bare "the password is" does not have there."""
    if ctx.speaker == "agent":
        return
    for t in typed_login.on_line(line, base, above):
        value = line[t.start - base:t.end - base]
        ends = _ends_sentence(line, t.end - base)
        if not _password_value(value, quoted=False, mine=t.who, weak=False, ends=ends, agent=False) or typed_login.technical(value):
            continue
        random = typed_login.random_like(value)
        if typed_login.mixed(value):
            if not (random or t.rule in ("after", "before") and (t.who or t.act and not t.weak)):
                continue
            sure = not t.weak or t.who or t.act       # "la clave es <value>" alone: as :func:`_sure_password` has it
        elif t.rule != "after" or not t.act or value.casefold() in _NOT_TYPED:
            continue
        elif value.isdigit():
            if t.weak or not ends or not t.who and len(value) < 6:
                continue
            sure = True
        elif "@" in line:
            sure = False                # "log in with <email> and password <word>": may be the word it is
        else:
            continue
        yield Hit(PASSWORD, t.start, t.end, sure)


# ---- key -----------------------------------------------------------------------------------------------------------

#: Vendor shapes. `episode_scrub` replaces every one of these at capture (the last eight since 2026-11-06), so a hit means a
#: body older than that. ``(?<![A-Za-z0-9])``, not ``\b``: a word boundary does not fall after an underscore.
_VENDOR_RES: tuple[re.Pattern[str], ...] = tuple(re.compile(p) for p in (
    r"(?<![A-Za-z0-9])sk-(?:ant-|proj-|or-)?[A-Za-z0-9_-]{20,}",
    r"(?<![A-Za-z0-9])(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}",
    r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{20,}",
    r"(?<![A-Za-z0-9])xox[abopr]s?-[A-Za-z0-9-]{10,}",
    r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}\b",
    r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{30,}",
    r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    # `episode_scrub` takes these too since 2026-11-06:
    r"(?<![A-Za-z0-9])[sr]k_live_[A-Za-z0-9]{16,}",
    r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])npm_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9])SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}",
    r"(?<![A-Za-z0-9])xai-[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9])gsk_[A-Za-z0-9]{30,}",
    r"(?<![A-Za-z0-9])pplx-[A-Za-z0-9]{30,}",
))
#: A whole PEM block: the header alone is every TLS tutorial.
_PEM_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/=\s]{64,}?-----END [A-Z ]*PRIVATE KEY-----")
_URL_CRED_RE = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqps?|ftp|sftp|ssh|smb|https?)"
    r"://[^\s:/@]*:(?P<value>[^\s:/@]{2,})@(?P<host>[^\s/]+)", re.IGNORECASE)
#: A host that is only a stand-in ("postgres://admin:pw@…", "@<host>", "@HOST"): a connection string written as an
#: example, in a brief or a bug report, names no server and holds no credential.
_PLACEHOLDER_HOST_RE = re.compile(r"^(?:…|\.{2,}|<[^>]*>|\{[^}]*\}|\[[^\]]*\]|\$\{?\w+\}?|host(?:name)?|example(?:\.\w+)?)[.,;:!?)\]]*$",
                                  re.IGNORECASE)
#: A database's own name doubling as its dev password: every local connection string in every README.
_URL_DEFAULTS = frozenset({"postgres", "postgresql", "mysql", "root", "redis", "mongo", "mongodb", "guest", "rabbitmq",
                           "localhost", "pass", "pwd", "user"})
_ENV_LINE_RE = re.compile(
    r"^\s*(?:export\s+)?[A-Z][A-Z0-9_]*(?:PASSWORD|PASSWD|PWD|SECRET|SECRET_KEY|API_KEY|APIKEY|ACCESS_KEY|PRIVATE_KEY|AUTH_TOKEN"
    r"|ACCESS_TOKEN|REFRESH_TOKEN)"
    r"\s*=\s*['\"]?(?P<value>[^\s'\"#]{8,})['\"]?\s*$")
#: What an env line's value must not look like: code, or a path. Not the ``/.*/`` rule of `_CODE_CHARS_RE`: a real AWS
#: secret key has slashes in it.
_ENV_CODE_RE = re.compile(r"[(){}<>\[\]$\\|;^]|=>|->|::|^[.\-/~@]|\.(?:py|js|ts|md|env|json|ya?ml|txt|sh|swift|html?|com|org|net)$",
                          re.IGNORECASE)


#: "api key: <value>", said in words: `episode_scrub` wants ``api_key`` and 12+ characters joined by ``=``/``:``, which a
#: spaced "api key" and "is" get past.
_SAID_KEY_RE = re.compile(
    r"\b(?:api\s+key|api\s+token|access\s+token|auth\s+token|clave\s+(?:de\s+)?(?:la\s+)?api|bearer)\b"
    r"(?:\s*[:=]|\s+(?:is|es))?\s*(?P<value>[A-Za-z0-9._~+/=-]{16,})", re.IGNORECASE)


def _keys(line: str, base: int, ctx: Context) -> Iterable[Hit]:
    for rx in _VENDOR_RES:
        for m in rx.finditer(line):
            value = m.group(0)
            if not (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)):
                continue  # "sk-learn-contrib-something": a name, not a key
            if value.startswith("sk-") and value == value.lower() and value.count("-") >= 2:
                continue  # "sk-kogptv2-kormath-causal": a model's name
            if _PLACEHOLDER_RE.search(value[3:]):
                continue
            yield Hit(KEY, base + m.start(), base + m.end())
    if ctx.speaker == "agent":
        return
    for m in _URL_CRED_RE.finditer(line):
        value = m.group("value")
        if value.casefold() in _URL_DEFAULTS or (value.isdigit() and len(value) <= 5):     # a default, or a port
            continue
        if _PLACEHOLDER_HOST_RE.match(re.sub(r":\d*$", "", m.group("host"))):
            continue
        if not _CODE_CHARS_RE.search(value) and not episode_scrub.placeholder_value(value) and value.casefold() not in _CODE_VALUE:
            yield Hit(KEY, base + m.start("value"), base + m.end("value"))
    if not ctx.fenced:
        for m in _SAID_KEY_RE.finditer(line):
            value = m.group("value")
            if (any(c.isdigit() for c in value) and any(c.isalpha() for c in value) and not value.endswith("...")
                    and not _IDENTIFIER_RE.match(value) and not _PLACEHOLDER_RE.search(value)):
                yield Hit(KEY, base + m.start("value"), base + m.end("value"))
    m = _ENV_LINE_RE.match(line)
    if m:
        value = m.group("value")
        if (any(c.isdigit() for c in value) and any(c.isalpha() for c in value)
                and not _ENV_CODE_RE.search(value) and not episode_scrub.placeholder_value(value)):
            yield Hit(KEY, base + m.start("value"), base + m.end("value"))


# ---- card ----------------------------------------------------------------------------------------------------------

_CARD_RE = re.compile(r"(?<![\w.,/+-])(?:\d[ -]?){12,18}\d(?![\w/+-]|[.,]\d)")
_CARD_WORD_RE = re.compile(
    r"\b(?:card|credit|debit|visa|master\s?card|amex|american express|discover|tarjeta|cr[eé]dito|d[eé]bito|cart[aã]o|"
    r"carte|kreditkarte|cvv|cvc)\b", re.IGNORECASE)
_CVV_RE = re.compile(r"\b(?:cvv2?|cvc2?|c[oó]digo de seguridad)\b\s*(?:is|es|:|=)?\s*(?P<value>\d{3,4})\b", re.IGNORECASE)
#: Issuers' published test numbers, in every payments integration ever discussed.
_TEST_CARDS = frozenset({
    "4242424242424242", "4000056655665556", "4111111111111111", "4012888888881881", "4222222222222", "5555555555554444",
    "5200828282828210", "5105105105105100", "378282246310005", "371449635398431", "6011111111111117", "6011000990139424",
    "3056930009020004", "30569309025904", "38520000023237", "3566002020360505", "3530111333300000", "6200000000000005",
    "4000000000000002", "4000000000009995", "4000000000000069", "4000000000000127", "4000000000000119",
    "2223003122003222", "5425233430109903", "4917610000000000", "378734493671000", "6250941006528599",
})


def _luhn(digits: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(digits)):
        d = ord(c) - 48
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _issuer_length(digits: str) -> bool:
    n, a, b, c, d = len(digits), digits[:1], digits[:2], digits[:3], digits[:4]
    if a == "4":
        return n in (13, 16, 19)                                     # Visa
    if "51" <= b <= "55" or "2221" <= d <= "2720":
        return n == 16                                               # Mastercard
    if b in ("34", "37"):
        return n == 15                                               # American Express
    if d == "6011" or b == "65" or "644" <= c <= "649":
        return n in (16, 19)                                         # Discover
    if b in ("36", "38") or "300" <= c <= "305":
        return n == 14                                               # Diners
    if "3528" <= d <= "3589":
        return n in (16, 19)                                         # JCB
    if b == "62":
        return 16 <= n <= 19                                         # UnionPay
    return False


def _card_layout(raw: str, digits: str) -> bool:
    """Written the way a card is printed: 4-4-4-4, or Amex's 4-6-5, with a separator."""
    groups = [g for g in re.split(r"[ -]", raw) if g]
    lengths = [len(g) for g in groups]
    return lengths in ([4, 4, 4, 4], [4, 6, 5], [4, 6, 4], [4, 4, 4, 4, 3], [4, 4, 4, 1])


def _cards(line: str, base: int, ctx: Context) -> Iterable[Hit]:
    word = _CARD_WORD_RE.search(line) is not None
    for m in _CARD_RE.finditer(line):
        raw = m.group(0)
        digits = re.sub(r"\D", "", raw)
        if not 13 <= len(digits) <= 19 or digits in _TEST_CARDS or len(set(digits)) < 4:
            continue
        if not _issuer_length(digits) or not _luhn(digits):
            continue
        if word or _card_layout(raw, digits):
            yield Hit(CARD, base + m.start(), base + m.end())
    if ctx.speaker != "agent":
        for m in _CVV_RE.finditer(line):
            yield Hit(CARD, base + m.start("value"), base + m.end("value"))


# ---- bank ----------------------------------------------------------------------------------------------------------

_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]){11,30}\b")
_IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29, "BY": 28,
    "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18,
    "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22,
    "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20, "LB": 28, "LC": 32, "LI": 21, "LT": 20,
    "LU": 20, "LV": 21, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15,
    "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19,
    "SK": 24, "SM": 27, "ST": 25, "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20,
}
#: The examples in every IBAN explainer and library's tests.
_DOC_IBANS = frozenset({
    "GB82WEST12345698765432", "GB29NWBK60161331926819", "DE89370400440532013000", "FR1420041010050500013M02606",
    "ES9121000418450200051332", "NL91ABNA0417164300", "IT60X0542811101000000123456", "BE68539007547034",
    "CH9300762011623852957", "AT611904300234573201", "PL61109010140000071219812874", "PT50000201231234567890154",
})
_CLABE_RE = re.compile(r"\bclabe\b[^\d\n]{0,30}(?P<value>\d{18})\b", re.IGNORECASE)
_ACCOUNT_RE = re.compile(
    r"\b(?:(?:bank\s+)?account\s+(?:number|no\.?|#)|routing\s+number|n[uú]mero\s+de\s+cuenta|no\.?\s+de\s+cuenta|"
    r"cuenta\s+(?:bancaria|corriente|de\s+ahorros?|monetaria)|n[uú]mero\s+de\s+la\s+cuenta|conta\s+banc[aá]ria|"
    r"checking\s+account(?:\s+number)?|savings\s+account(?:\s+number)?)\b(?:\s+(?:del?|en)\s+\w+){0,2}"
    r"(?:\s+(?:is|es|era|was|:|=))?\s*:?\s*(?P<value>\d[\d -]{5,24}\d)\b", re.IGNORECASE)


def _iban_ok(raw: str) -> bool:
    iban = re.sub(r"[ -]", "", raw)
    if iban in _DOC_IBANS or _IBAN_LENGTHS.get(iban[:2]) != len(iban):
        return False
    moved = iban[4:] + iban[:4]
    try:
        return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
    except ValueError:
        return False


def _clabe_ok(digits: str) -> bool:
    weights = (3, 7, 1) * 6
    total = sum(int(d) * weights[i] % 10 for i, d in enumerate(digits[:17]))
    return (10 - total % 10) % 10 == int(digits[17])


def _banks(line: str, base: int, ctx: Context) -> Iterable[Hit]:
    for m in _IBAN_RE.finditer(line):
        if _iban_ok(m.group(0)):
            yield Hit(BANK, base + m.start(), base + m.end())
    if ctx.speaker == "agent":
        return
    for m in _CLABE_RE.finditer(line):
        if _clabe_ok(m.group("value")):
            yield Hit(BANK, base + m.start("value"), base + m.end("value"))
    for m in _ACCOUNT_RE.finditer(line):
        digits = re.sub(r"\D", "", m.group("value"))
        if _DATE_RE.match(m.group("value").strip()):
            continue
        if 6 <= len(digits) <= 24 and len(set(digits)) >= 3 and not digits.startswith("1234567"):
            yield Hit(BANK, base + m.start("value"), base + m.end("value"), False)   # nothing to check it against


# ---- id ------------------------------------------------------------------------------------------------------------

_SSN_RE = re.compile(r"\b(?:ssn|my\s+social|social\s+security(?:\s+(?:number|no\.?|#))?)\b[^\d\n]{0,24}(?P<value>\d{3}-?\d{2}-?\d{4})\b", re.IGNORECASE)
_DNI_RE = re.compile(r"\b(?:dni|nie|nif)\b[^\w\n]{0,4}(?:\b(?:es|is|:)\b)?[^\w\n]{0,4}(?P<value>[XYZ]?\d{7,8}-?[A-Z])\b", re.IGNORECASE)
_CURP_RE = re.compile(r"\b[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d\b")
_NAMED_ID_RE = re.compile(
    r"\b(?:pass?port(?:\s+(?:number|no\.?|#))?|pasaporte|passaporte|reisepass|"
    r"(?:my|mi)\s+(?:dpi|cui|c[eé]dula|curp|rfc|nss|nit|rut|cuil|cuit|ine)|"
    r"(?:dpi|cui|c[eé]dula(?:\s+de\s+identidad)?|curp|rfc|nss|nit|rut|cuil|cuit)"
    r"(?:\s+de\s+[\w\s]{1,24}?)?\s+(?:number|n[uú]mero|no\.?|es|is|:)|"
    r"driver'?s?\s+licen[cs]e(?:\s+(?:number|no\.?|#))?|licencia\s+de\s+conducir|tax\s+id|n[uú]mero\s+de\s+identidad|"
    r"documento\s+de\s+identidad|national\s+id(?:\s+number)?)\b"
    r"(?:\s+(?:number|n[uú]mero|no\.?|is|es|was|era|:|=)){0,3}\s*:?\s*(?P<value>[A-Z0-9][A-Z0-9 -]{4,22}[A-Z0-9])\b",
    re.IGNORECASE)
_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def _dni_ok(raw: str) -> bool:
    raw = raw.upper().replace("-", "")
    number = raw[:-1].replace("X", "0").replace("Y", "1").replace("Z", "2")
    return number.isdigit() and _DNI_LETTERS[int(number) % 23] == raw[-1]


def _ssn_ok(raw: str) -> bool:
    d = raw.replace("-", "")
    return d[:3] not in ("000", "666") and d[0] != "9" and d[3:5] != "00" and d[5:] != "0000" and d != "123456789"


def _ids(line: str, base: int, ctx: Context) -> Iterable[Hit]:
    if ctx.speaker == "agent":
        return
    for m in _SSN_RE.finditer(line):
        if _ssn_ok(m.group("value")):
            yield Hit(ID, base + m.start("value"), base + m.end("value"))
    for m in _DNI_RE.finditer(line):
        if _dni_ok(m.group("value")):
            yield Hit(ID, base + m.start("value"), base + m.end("value"))
    for m in _CURP_RE.finditer(line):
        yield Hit(ID, base + m.start(), base + m.end())
    for m in _NAMED_ID_RE.finditer(line):
        value = m.group("value")
        digits = sum(c.isdigit() for c in value)
        if (digits >= 5 and digits >= len(value.replace(" ", "").replace("-", "")) / 2 and not _year(value)
                and "12345" not in value):
            # Only the token that opens the value: a following word is a sentence going on.
            first = re.match(r"[A-Z0-9-]+(?:\s\d[\d-]*)*", value, re.IGNORECASE)
            opening = first.group(0) if first else value
            # "my passport expires 2031-05-01": a word opens it, so it is a sentence about the passport, not its number.
            if not any(c.isdigit() for c in opening.split()[0]) or _DATE_RE.match(opening):
                continue
            end = m.start("value") + (first.end() if first else len(value))
            # Nothing checks these numbers; a claim on it ("my", "mi", "number") is what there is.
            claimed = re.match(r"(?:my|mi)\s|.*\b(?:number|n[uú]mero)\b", m.group(0), re.IGNORECASE) is not None
            yield Hit(ID, base + m.start("value"), base + end, claimed)


# ---- seed ----------------------------------------------------------------------------------------------------------

#: The BIP-39 lists (bitcoin/bips, sha256 checked in the tests). English is what nearly every wallet shows; Spanish is the
#: other language this detector reads. A word is matched without its accents, as wallets accept it typed.
_BIP39_DIR = Path(__file__).resolve().parents[1] / "data" / "bip39"
_BIP39_FILES = ("english.txt", "spanish.txt")
#: A phrase is 12 to 24 words. A longer run of list words is a list, not a phrase (or the phrase and the words after it,
#: which its checksum still finds inside).
_SEED_MIN, _SEED_MAX = 12, 30
_SEED_SIZES = (24, 21, 18, 15, 12)
_SEED_TOKEN_RE = re.compile(r"(?:[^\W\d_]|[\u0300-\u036f])+")   # a decomposed accent stays in its word
#: What may stand between two words of one phrase on a line: a space, a comma, or a number heading the next word.
_SEED_GAP_RE = re.compile(r"[ \t]*,?[ \t]*(?:\(?\d{1,2}[.):]?[ \t]+)?")
#: What may open a line that goes on with a phrase: a number or a bullet. And what may close one: a comma.
_SEED_LEAD_RE = re.compile(r"[ \t]*(?:(?:\(?\d{1,2}[.):]?|[-*•])[ \t]+)?")
_SEED_TAIL_RE = re.compile(r"[ \t]*,?[ \t]*")
#: Beside a phrase, what says it is one: a run with nothing to check it against is then still sure.
_SEED_WORD_RE = re.compile(
    r"\b(?:seed|mnemonic|recovery\s+(?:phrase|words?|key)|secret\s+(?:recovery\s+)?phrase|backup\s+phrase|wallet|"
    r"metamask|ledger|trezor|phantom|frase\s+(?:semilla|secreta|de\s+recuperaci[oó]n)|semilla|"
    r"palabras\s+(?:de\s+recuperaci[oó]n|secretas|clave)|cartera|billetera|monedero)\b", re.IGNORECASE)


def _plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c)).casefold()


@functools.lru_cache(maxsize=1)
def _wordlists() -> dict[str, tuple[int, ...]]:
    """Every list word, without its accents, as its index in each list (``-1``: not in that one). Twelve words are in
    both. An unreadable list is no list: the detector never fails a read."""
    out: dict[str, list[int]] = {}
    for n, name in enumerate(_BIP39_FILES):
        try:
            words = (_BIP39_DIR / name).read_text(encoding="utf-8").split()
        except OSError:
            continue
        for i, w in enumerate(words):
            out.setdefault(_plain(w), [-1] * len(_BIP39_FILES))[n] = i
    return {w: tuple(at) for w, at in out.items()}


def _seed_entropy(indices: list[int]) -> bytes | None:
    """BIP-39: the last ``n // 3`` bits of the words are the first bits of the SHA-256 of the rest. The rest (the
    entropy) when they are, else ``None``. A random run of list words passes one time in 16 (12 words) to one in 256 (24)."""
    n = len(indices)
    if n not in _SEED_SIZES:
        return None
    bits = 0
    for i in indices:
        bits = (bits << 11) | i
    cs = n * 11 // 33
    entropy = (bits >> cs).to_bytes((n * 11 - cs) // 8, "big")
    return entropy if hashlib.sha256(entropy).digest()[0] >> (8 - cs) == bits & ((1 << cs) - 1) else None


def _test_vector(entropy: bytes) -> bool:
    """The specification's own examples ("abandon … about", "legal winner …", "zoo … wrong"): one byte repeated. In every
    explainer and wallet library's tests, like a card issuer's test numbers; nobody's wallet."""
    return len(set(entropy)) == 1


def _seed_runs(rows: list[tuple[int, str, Context, int] | None]) -> Iterable[tuple[list[tuple[int, int, int]], list[int]]]:
    """Runs of words from one list, across lines when the phrase goes on there: ``(start, end, row)`` each, and their
    indices in that list. ``rows`` are the body's lines in order: ``(offset, text, ctx, turn)``, or ``None`` for one not
    read, which ends a run. Every word of every line read passes here once, so the common path is one lookup."""
    words = _wordlists()
    run: list[tuple[int, int, int]] = []
    at: list[tuple[int, ...]] = []
    lists: set[int] = set()
    last: tuple[int, int, int] | None = None          # (row, end within the row, turn) of the run's last word

    def done():
        if len(run) >= _SEED_MIN:
            n = min(lists)
            return run, [a[n] for a in at]
        return None

    for r, row in enumerate(rows):
        if row is None:
            if (out := done()) is not None:
                yield out
            run, at, last = [], [], None
            continue
        base, text, _ctx, turn = row
        for m in _SEED_TOKEN_RE.finditer(text):
            token = m.group(0)
            got = words.get(token.lower() if token.isascii() else _plain(token))
            if got is None:
                if last is not None:
                    if (out := done()) is not None:
                        yield out
                    run, at, last = [], [], None
                continue
            mine = {n for n, i in enumerate(got) if i >= 0}
            follows = False
            if last is not None and last[2] == turn and mine & lists:
                if last[0] == r:
                    follows = _SEED_GAP_RE.fullmatch(text, last[1], m.start()) is not None
                elif last[0] == r - 1:
                    follows = (_SEED_TAIL_RE.fullmatch(rows[r - 1][1], last[1]) is not None
                               and _SEED_LEAD_RE.fullmatch(text, 0, m.start()) is not None)
            if follows:
                lists &= mine
            else:
                if (out := done()) is not None:
                    yield out
                run, at, lists = [], [], mine
            run.append((base + m.start(), base + m.end(), r))
            at.append(got)
            last = (r, m.end(), turn)
    if (out := done()) is not None:
        yield out


def _seeds(rows: list[tuple[int, str, Context, int] | None]) -> Iterable[Hit]:
    """A recovery phrase. A person's run of 12 or more list words, mostly different, is one: no prose this was measured
    on (21,470 files of docs, code and package text) held more than ten in a row. Sure when an aligned window's checksum
    holds, or a recovery word stands on its lines or the two before. An agent's reply or a code fence counts only on the
    checksum: a model writing out a phrase it made is the one case it does that."""
    for run, indices in _seed_runs(rows):
        if not _SEED_MIN <= len(run) <= _SEED_MAX or len(set(indices)) * 4 < len(run) * 3:
            continue
        entropies = [e for size in _SEED_SIZES if size <= len(run) for i in range(len(run) - size + 1)
                     if (e := _seed_entropy(indices[i:i + size])) is not None]
        if any(_test_vector(e) for e in entropies):
            continue
        checked = bool(entropies)
        first, last_row = run[0][2], run[-1][2]
        ctx = rows[first][2]
        if (ctx.speaker == "agent" or ctx.fenced) and not checked:
            continue
        near = " ".join(rows[i][1] for i in range(max(0, first - 2), last_row + 1) if rows[i] is not None)
        yield Hit(SEED, run[0][0], run[-1][1], checked or _SEED_WORD_RE.search(near) is not None)


# ---- reading a body ------------------------------------------------------------------------------------------------

_FENCE_RE = re.compile(r"^\s*(?:(?:user|human|assistant|ai|chatgpt|claude|system|speaker:[^:]*)\s*:\s*)?(?:```|~~~)", re.IGNORECASE)
#: Quick refusal: a line none of the families could match costs one search.
_ANY_RE = re.compile(
    rf"\d{{3,}}|{_WORD}|(?<![A-Za-z0-9])(?:sk|ghp|gho|ghu|ghs|ghr|github_pat|glpat|npm|hf|SG|xai|gsk|pplx|rk)[-_.]|(?<![A-Za-z0-9])(?:xox|AKIA|AIza|eyJ)|://|"
    r"@|\s/\s|\bp\s*[:=]|PASSWORD|PASSWD|SECRET|_KEY|_TOKEN|\bapi\s+(?:key|token)|\b(?:access|auth)\s+token|\bbearer\b|\bssn\b|\bcvc|\bcvv", re.IGNORECASE)


def find_in_line(line: str, base: int, ctx: Context, above: Iterable[str] = ()) -> list[Hit]:
    """Every likely value on one line; ``base`` is the line's offset in its text, ``above`` the turn's lines before it."""
    if ctx.speaker == "skip" or not (_ANY_RE.search(line) or (above and typed_login.after_who(line, above))):
        return []
    hits: list[Hit] = list(_keys(line, base, ctx))
    if ctx.fenced:
        return hits                 # code and logs: vendor shapes only
    hits.extend(_cards(line, base, ctx))
    hits.extend(_banks(line, base, ctx))
    hits.extend(_ids(line, base, ctx))
    hits.extend(_passwords(line, base, ctx))
    hits.extend(_typed(line, base, ctx, above))
    return hits


def _dedupe(hits: list[Hit]) -> list[Hit]:
    out: list[Hit] = []
    for hit in sorted(hits, key=lambda h: (h.start, -(h.end - h.start), not h.sure, KINDS.index(h.kind))):
        if out and hit.start < out[-1].end:
            continue                # the first, longest reading of a span stands
        out.append(hit)
    return out


def find(text: str, *, harness: bool = False, override: str | None = None, gaps=()) -> list[Hit]:
    """Every likely value in ``text`` (a stored body), in order, with who said each line read from its markers."""
    if not text:
        return []
    saved = override == evidence.SAVE_KIND
    hits: list[Hit] = []
    fenced = False
    offset = 0
    if "PRIVATE KEY-----" in text and not saved:
        hits.extend(Hit(KEY, m.start(), m.end()) for m in _PEM_RE.finditer(text))
    speaker = "skip" if saved else ("agent" if override in ("assistant", evidence.AGENT_KIND) else "person")
    rows: list[tuple[int, str, Context, int] | None] = []     # every line as read, for what runs across lines
    turn = 0
    above: list[str] = []            # the last two lines of this turn, for a login written one line each
    asked = False                    # the agent's last turn asked for a password
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        if saved and line.startswith("## "):
            # The person's own section of a saved record (a reason, a book's note) is theirs, not the page's (ROR-95).
            speaker = "person" if line.rstrip() in evidence.PERSON_SECTIONS else "skip"
        marker = evidence._marker(line)
        content_at = 0
        if marker is not None:
            fenced = False           # a new turn closes whatever the last one left open
            turn += 1
            kind = marker[0]
            content_at = marker[2]
            above = []
            if not saved:
                # Rulings 57, 58: a relayed person's turn is the model's account for provenance, but it carries what the
                # person typed, so it is read as theirs here: their password stays out of an engine's read.
                relayed = marker[1].startswith("relayed") or (kind == "user" and override == "assistant")
                speaker = ("person" if relayed
                           else "agent" if kind == "assistant" or override in ("assistant", evidence.AGENT_KIND)
                           else "skip" if kind in ("media", "page", "gap") else "person")
        if _FENCE_RE.match(line):
            fenced = not fenced
            rows.append(None)
        elif speaker != "skip" and not evidence.touches_gap(offset, offset + len(line), gaps):
            ctx = Context(speaker=speaker, harness=harness, fenced=fenced)
            words = line[content_at:]
            hits.extend(find_in_line(words, offset + content_at, ctx, above))
            if speaker == "agent":
                asked = (asked and marker is None) or _ASKS_RE.search(words) is not None
            elif asked and words.strip():
                asked = False
                m = _ANSWER_RE.match(words)
                if m and typed_login.mixed(m.group("value")) and _password_value(
                        m.group("value"), quoted=False, mine=True, weak=False, ends=True, agent=False) and not typed_login.technical(m.group("value")):
                    hits.append(Hit(PASSWORD, offset + content_at + m.start("value"), offset + content_at + m.end("value")))
            above = [*above[-1:], words]
            rows.append((offset + content_at, words, ctx, turn))
        else:
            rows.append(None)
        offset += len(raw)
    hits.extend(_seeds(rows))
    return _dedupe(hits)


def find_in_episode(episode: dict, text: str | None = None) -> list[Hit]:
    """:func:`find` over a Sleep episode dict: its own record says whose words these are and whether it is a session."""
    body = episode.get("content") if text is None else text
    override = episode.get(authorship.KEY)
    harness = bool(episode.get("harness") or episode.get("capture_kind") == "transcript")
    return find(str(body or ""), harness=harness, override=override, gaps=tuple(episode.get("gaps") or ()))


def values_of(text: str, hits: Iterable[Hit]) -> tuple[str, ...]:
    """The distinct words the hits cover, longest first. In-process only: for taking them back out of what a model
    wrote and of the pages they reached. Never stored, logged or returned on any wire."""
    return tuple(sorted({text[h.start:h.end] for h in hits}, key=len, reverse=True))


def replace_hits(text: str, hits: Iterable[Hit], mark: str) -> str:
    """``text`` with each hit replaced by ``mark`` (``{kind}`` filled in). Offsets move, so never for a stored span."""
    out: list[str] = []
    at = 0
    for hit in sorted(hits, key=lambda h: h.start):
        if hit.start < at:
            continue
        out.append(text[at:hit.start])
        out.append(mark.format(kind=hit.kind))
        at = hit.end
    out.append(text[at:])
    return "".join(out)


def held_text(text: str, lo: int, hi: int, hits: Iterable[Hit]) -> str:
    """``text[lo:hi]`` as an engine reads it when these are held back. A hit across the edge of the slice is covered
    for the part inside it; a value is never cut in two with half of it left showing."""
    inside = [Hit(h.kind, max(h.start, lo) - lo, min(h.end, hi) - lo, h.sure) for h in hits if h.start < hi and h.end > lo]
    return replace_hits(text[lo:hi], inside, HELD_MARK)


# ---- by value --------------------------------------------------------------------------------------------------------

#: A line that speaks of a secret. A value that could be an ordinary word or number is only ever taken out on such a line.
_SPEAKS_RE = re.compile(
    rf"\b(?:{_WORD}|login|credentials?|pin|account|cuenta|clabe|iban|routing|passport|pasaporte|dni|dpi|cui|curp|ssn|"
    r"licen[cs]e|licencia|c[eé]dula|nit|rfc|tax\s+id)\b|\[(?:held back|removed)", re.IGNORECASE)


#: A password is not repeated widely. A token more than this many OTHER conversations hold is a word of this bank,
#: whatever one line called it: it does not travel on Remove, and the door does not mask it by value.
RARE_CONVERSATIONS = 3


class Guarded(str):
    """A value that looks like a token and has not earned that: unsure, or common in this bank. :func:`distinctive` says no,
    so everything by value treats it as it treats a common word: only a line that speaks of a secret, only where tied."""


def distinctive(value: str) -> bool:
    """Is this exact token evidence by itself? A word (``guatemala``) or a short number is not: found elsewhere, it is
    almost surely that word. Anything mixed, or a long number, is: finding it again means finding it again. Unless
    :class:`Guarded`."""
    if isinstance(value, Guarded):
        return False
    v = value.strip()
    if len(v) < 6 or all(c.isalpha() for c in v):
        return False
    return not (v.isdigit() and len(v) < 8)


_patterns: dict[str, re.Pattern[str]] = {}


def _pattern(value: str) -> re.Pattern[str]:
    """Whole-token, case-sensitive, never fuzzy. Also finds a value as a JSON string writes it, and a long card or account
    number whatever separates its groups (a model reformats those), and a mixed value with or without the ``!`` that closed
    it where it was stated (an agent's echo drops it). Nothing else about a value is loosened."""
    key = value
    found = _patterns.get(key)
    if found is not None:
        return found
    stem = value.rstrip("!")
    bang = "!*" if stem != value and _mixed(stem) else ""
    if bang:
        value = stem
    compact = re.sub(r"[ -]", "", value)
    if len(compact) >= 12 and compact.isalnum() and sum(c.isdigit() for c in compact) * 2 >= len(compact):
        core = r"[ -]?".join(re.escape(c) for c in compact)
    else:
        spelled = {value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}
        core = "|".join(re.escape(v) for v in sorted(spelled, key=len, reverse=True))
    found = re.compile(rf"(?<![\w])(?:{core}){bang}(?![\w])")
    if len(_patterns) > 4096:
        _patterns.clear()
    _patterns[key] = found
    return found


def holds(text: str, value: str) -> bool:
    return bool(value) and _pattern(value).search(text) is not None


def occurrences(text: str, value: str, kind: str, sure: bool = True) -> list[Hit]:
    """Every whole-token place ``value`` stands in ``text``."""
    return [Hit(kind, m.start(), m.end(), sure) for m in _pattern(value).finditer(text)]


def with_echoes(text: str, hits: Iterable[Hit]) -> list[Hit]:
    """``hits`` plus everywhere else in ``text`` the same value stands: "my password is X", then an agent's "Logged in with
    X". Only for a distinctive value: a word that was called a password stays where it was called one."""
    hits = list(hits)
    seen: dict[str, Hit] = {}
    for h in hits:
        value = text[h.start:h.end]
        if distinctive(value) and (value not in seen or (h.sure and not seen[value].sure)):
            seen[value] = h
    out = list(hits)
    for value, h in seen.items():
        out.extend(occurrences(text, value, h.kind, h.sure))
    return _dedupe(out)


def take_out(text: str, marks: dict[str, str], *, speaks: bool = False) -> tuple[str, int]:
    """``text`` with each value of ``marks`` replaced by its mark, longest first. A distinctive value goes wherever it
    stands; any other only on a line that speaks of a secret (or everywhere when the caller already knows: ``speaks``)."""
    total = 0
    for value in sorted(marks, key=len, reverse=True):
        if not value:
            continue
        mark = marks[value]
        rx = _pattern(value)
        if speaks or distinctive(value):
            text, n = rx.subn(lambda _m: mark, text)
            total += n
        elif rx.search(text):
            lines = text.split("\n")
            for i, line in enumerate(lines):
                if _SPEAKS_RE.search(line):
                    lines[i], n = rx.subn(lambda _m: mark, line)
                    total += n
            text = "\n".join(lines)
    return text, total


def speaks_of_a_secret(text: str) -> bool:
    return _SPEAKS_RE.search(text) is not None


def key_names_a_secret(key) -> bool:
    """Does a field's name say its value is a secret (``password``, ``wifi_password``, ``bankAccount``)? Then the field
    speaks of one as a line would: a value read by itself never shows the key beside it."""
    if not isinstance(key, str) or not key:
        return False
    return speaks_of_a_secret(re.sub(r"(?<=[a-z])(?=[A-Z])|[_\-.]+", " ", key))


def strip_values(text: str, values: Iterable[str], mark: str = "[removed]") -> tuple[str, int]:
    """``text`` with each exact value, as a whole token, replaced by ``mark``: case-sensitive, never fuzzy, whatever the
    value is. For a place already known to be about that value (a conversation's own title)."""
    return take_out(text, {v: mark for v in values}, speaks=True)


def strip_in(value, values: tuple[str, ...], mark: str = "[removed]") -> tuple[object, int]:
    """A model's answer about one conversation (any shape of dict, list and str) without that conversation's ``values``.
    Whatever a value is: the model read it there, and a wrong alarm costs its word on the pages until the person leaves it
    (ruling 60). Keys stay."""
    if isinstance(value, str):
        return strip_values(value, values, mark)
    if isinstance(value, dict):
        out, total = {}, 0
        for k, v in value.items():
            out[k], n = strip_in(v, values, mark)
            total += n
        return out, total
    if isinstance(value, list):
        items, total = [], 0
        for v in value:
            item, n = strip_in(v, values, mark)
            items.append(item)
            total += n
        return items, total
    return value, 0
