"""How a person types a login to an agent: "log in to <site> with <email> and password <value>" (G235, 2026-12-22).

One grammar for the two checks, so they cannot drift: `episode_scrub` takes the value out before anything is stored,
`sensitive_text` finds it for Sleep to hold back and ask about. This module only says where a value stands and what stands
beside it (:class:`Typed`); each caller keeps its own bar. Pure, no model, no I/O.

**What makes a token a password here** is the company it keeps, never the word alone: a coding session says "password" all
day. ``who``: an email, a username or "as <name>" beside it. ``act``: a verb that hands it over ("use", "log in", "entra",
"mete"). ``bare``: neither, only the word right before it, so the token must look random by itself (:func:`random_like`).
A name with a number ("iPhone17", "sha256", "PR1551") is never random and, beside a login, still not a value when it is a
technical word (:func:`technical`).

**Capture is permanent**, so :attr:`Typed.handed_over` asks for all of it: a login or a verb beside it, letters and digits,
eight characters, and no "remember this": a password told to be kept is the person's to decide on (Sleep asks)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

_STRONG = (r"password|passwd|pswd|passphrase|passcode|pwd|contrase[nñ]a|senha|mot de passe|passwort|kennwort")
_WEAK = r"clave|pass|pw"
WORD = rf"(?:{_STRONG}|{_WEAK})"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_USER = r"user(?:\s?name)?|login|usuario|e-?mail|correo|account|cuenta"
_NAME = rf"(?:{_EMAIL}|[A-Za-z][\w.-]{{1,40}})"
_NOT_NAME = (r"(?:and|or|with|y|e|o|con|is|are|es|the|la|el|to|a|in|en|page|field|fields|form|name|id|table|role|can|my|mi|our|"
             r"new|this|that|so|ok|wi-?fi|router|vpn|gmail|netflix|icloud|bank|banco|"
             rf"cannot|required|{WORD})\b")

_WHO_RE = re.compile(
    rf"(?P<email>{_EMAIL})|\b(?:{_USER}|u)\s*(?:[:=]|\s(?:is|es)\s|\s)\s*(?!{_NOT_NAME}){_NAME}"
    rf"|\b(?:log(?:ged)?\s?in|sign(?:ed)?\s?in|connect|entra|accede|ingresa|inicia\s+sesi[oó]n|con[eé]ctate)\b[^.\n]{{0,60}}?\b(?:as|como|with)\s+(?!{_NOT_NAME}){_NAME}"
    r"|\bwith\s+root\b", re.IGNORECASE)
#: Verbs that hand a login over, and the nouns that announce one.
_ACT_RE = re.compile(
    r"\b(?:log\s?(?:me\s+)?(?:in|into)|sign\s?(?:me\s+)?(?:in|into|up)|log\s+on|login|authenticate|connect|unlock|opens?|access|enter|"
    r"type|use|using|try|fill|paste|put|set|make|create|creds?|credentials|"
    r"entra(?:r)?|inicia(?:r)?\s+sesi[oó]n|accede|ingresa|con[eé]ctate|abre|desbloquea|usa|usando|prueba|mete|pon|escribe|"
    r"teclea|introduce|los\s+datos|acceso|credenciales)\b", re.IGNORECASE)
#: Told to be kept: the person's to decide, so capture leaves it for Sleep's question.
_KEEP_RE = re.compile(r"\b(?:remember|save|note|keep|store|don'?t\s+(?:forget|lose)|recuerda|guarda|anota|apunta|acu[eé]rdate|no\s+olvides)\b",
                      re.IGNORECASE)
#: An address that is a place to copy to or clone from, not a login.
_REMOTE_RE = re.compile(r"\b(?:scp|rsync|git|clone)\b", re.IGNORECASE)
CODE_LINE_RE = re.compile(r"""^\s{4,}\S|[{}();]\s*$|\bdef\s|\bfunction\b|\bclass\s|\bconst\s|\blet\s|\bvar\s|\breturn\b|\bimport\b|\bself\.|=>|^\s*["'][\w-]+["']\s*:|^\s*[-*]?\s*`""")

_LINK = r"(?:\s*(?:[:=]|->)\s*|\s+(?:is|es|will\s+be|ser[aá])\s*:?\s+|'s\s+|\s*\(\s*|\s*,?\s+(?:it'?s|to|a)\s+|\s+)"
_VALUE = r"(?P<q>[\"'“`]?)(?P<value>[^\s\"'“”`]{4,64})"
#: "password <value>", with or without a link. ``link`` tells which.
_AFTER_RE = re.compile(rf"(?<![\w-])(?P<word>{WORD})(?P<link>{_LINK}){_VALUE}", re.IGNORECASE)
#: "p: <value>", only beside "u: <name>".
_SHORT_RE = re.compile(rf"\b(?:u|user)\s*[:=]\s*{_NAME}[\s,/|;]+(?P<word>p)\s*[:=]\s*{_VALUE}", re.IGNORECASE)
#: "<value> is my password", "<value> as the password", "<value> es la contraseña del correo".
_BEFORE_RE = re.compile(
    rf"(?<![^\s\"'“`(]){_VALUE}[\"'”`]?\s+(?:is|es|as|como)\s+(?:(?:the|my|our|la|mi|el)\s+)?(?P<word>{WORD})"
    r"(?=\s*(?:$|[.,;:!?)\n]|(?:for|to|of|on|btw|and|when|de|del|para|y|cuando)\b))", re.IGNORECASE)
#: "<email> / <value>", "bob / <value>", "<email> and <value>".
_PAIR_RE = re.compile(rf"(?P<who>(?<![/\w.+-]){_EMAIL}|(?<![\w/.@-])[A-Za-z][\w.-]{{1,30}}(?=\s+/\s))(?:\s*[/|,;:]\s*|\s+(?:and|y|with|con)\s+)"
                      rf"{_VALUE}", re.IGNORECASE)
_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_LONE_RE = re.compile(r"^\s*(?P<value>\S{6,64})\s*$")
#: A line that is only who signs in: "bob@example.com", "user: bob", "usuario bob".
_WHO_LINE_RE = re.compile(rf"^\s*(?:{_EMAIL}|(?:my\s+|mi\s+)?(?:{_USER}|u)\s*(?:[:=]|\s(?:is|es)\s|\s)\s*(?!{_NOT_NAME}){_NAME})\s*[,;.]?\s*$",
                          re.IGNORECASE)

_TRAIL = ".,;:!?)]}>…"
_TECH_WORD = (
    r"sha|md|base|oauth|utf|auth|saml|bcrypt|scrypt|argon|pbkdf|crypt|ios|ipados|android|python|node|iphone|ipad|macos|windows|"
    r"chrome|chromium|safari|firefox|edge|tls|ssl|ssh|rfc|iso|nist|aes|rsa|ed|ubuntu|debian|psql|postgres|nginx|redis|preview|"
    r"step|form|field|input|page|test|type|rule|case|version|level|part|phase|step|round|line|row|col|column|item|option|"
    r"api|csv|json|xml|html|css|http|https|zxcvbn|uuid|varchar|char|int|float|bits?|id|key|user|db|prod|dev|staging|bucket|log|"
    r"repo|build|release|sprint|expire|a[nñ]o|report|order|invoice|ticket|bug|issue|commit|pr")
#: A technical word and its number, a ticket, a version, a size, a date, a quarter, a hash. Never a password's shape.
_TECH_RE = re.compile(
    rf"(?:{_TECH_WORD})[-_.]?v?\d+(?:[.\-_]\d+)*[a-z]{{0,3}}|(?:id_|ssh-)\w+|[a-z]{{1,3}}\d{{1,3}}|v?\d+(?:[.\-_/:]\d+)*(?:[-.]?(?:alpha|beta|rc)\d*)?|"
    r"\d+(?:[.,]\d+)?-?[A-Za-z%]{1,10}\d?|Q[1-4][-/]?(?:19|20)\d\d|Q[1-4]\w*|(?:19|20)\d\d[-/.]\d\d?[-/.]\d\d?|0x[0-9a-f]+|[0-9a-f]{7,40}", re.IGNORECASE)
_SOFTWARE_RE = re.compile(rf"(?:{_TECH_WORD})[-_.]?v?\d+(?:[.\-_]\d+)*[a-z]{{0,3}}", re.IGNORECASE)
_TECH_CASED_RE = re.compile(r"[A-Z]{1,6}-?\d{1,6}(?:-\d+)*[A-Z]?|[a-z]+_[a-z_]+\d*|[a-z]+(?:[A-Z][a-z]+)+\d*|[A-Z][a-z]+\d{1,3}(?:\.\d+)?")
_CODE_RE = re.compile(r"[(){}<>\[\]$%\\|;,^@]|=>|->|::|\.\.|^[.\-/~#+]|^\w+=|/.*/|://|\*\*\*|•|"
                      r"\.(?:py|js|ts|md|env|json|ya?ml|txt|sh|swift|html?|com|org|net|git)$", re.IGNORECASE)


def technical(value: str) -> bool:
    """A name of something in software, or a number with a unit, a ticket, a version, a date: never a value."""
    return _TECH_RE.fullmatch(value) is not None or _TECH_CASED_RE.fullmatch(value) is not None or _CODE_RE.search(value) is not None


def software(value: str) -> bool:
    """A technical word and its number ("varchar255", "iPhone17"), whatever a sentence calls it."""
    return _SOFTWARE_RE.fullmatch(value) is not None


def mixed(value: str) -> bool:
    """Letters and digits together."""
    return any(c.isdigit() for c in value) and any(c.isalpha() for c in value)


def random_like(value: str) -> bool:
    """No word anyone writes: eight characters or more, letters and digits, and either a capital after the first letter, or
    a digit with letters on both sides, or a symbol between letters and digits."""
    if len(value) < 8 or not mixed(value) or technical(value):
        return False
    inner_capital = re.search(r"[a-z\d].*[A-Z]", value) is not None and re.search(r"[a-z]", value) is not None
    inside = re.search(r"[A-Za-z]\d+[A-Za-z]", value) is not None
    joined = re.search(r"[A-Za-z][^\w\s]\d|\d[^\w\s][A-Za-z]|[A-Za-z]_\d", value) is not None
    return inner_capital or inside or joined


@dataclass(frozen=True)
class Typed:
    """A value where someone types one. ``rule``: ``after`` the word, ``before`` it, a ``pair`` with who signs in, or
    ``alone`` on the line after them. Offsets are the caller's text's; never the value."""
    start: int
    end: int
    rule: str
    who: bool
    act: bool
    linked: bool
    keep: bool
    weak: bool = False          # the word is "clave", "pass" or "pw", which mean other things too

    def handed_over(self, value: str) -> bool:
        """Sure enough to take out for good (see the module)."""
        if self.keep or self.rule == "alone" or len(value) < 8 or not mixed(value) or technical(value):
            return False
        if self.rule == "pair":                 # no word says it is a password: "invite <email> and alice2024"
            return self.act and random_like(value)
        return self.who or self.act and (not self.linked or random_like(value))


def _trim(value: str, after: str) -> str:
    """``value`` without the punctuation that closes its sentence. A ``!`` right after a mixed value is part of it when no
    space follows, as `sensitive_text` reads it."""
    end = stop = len(value.rstrip(_TRAIL))
    while value[stop:stop + 1] == "!":
        stop += 1
    return value[:stop] if stop > end and mixed(value[:end]) and not (value[stop:] + after)[:1].isspace() else value[:end]


def on_line(line: str, base: int, above: Iterable[str] = ()) -> list[Typed]:
    """Every place on ``line`` where a value is typed as a password, whatever the value is worth. ``above``: the lines right
    before it in the same turn, nearest last (who signs in often stands there)."""
    if CODE_LINE_RE.search(line):
        return []
    above = [a for a in above if a.strip()][-2:]
    who_above = any(_WHO_LINE_RE.match(a) for a in above)
    out: list[Typed] = []
    keep = _KEEP_RE.search(line) is not None

    def add(m: re.Match[str], rule: str, *, linked: bool, who: bool) -> None:
        value = _trim(m.group("value"), line[m.end("value"):])
        start = m.start("value")
        shown = line[start - 1:start] == "(" and line[start + len(value):][:1] == ")"     # "the password (<value>) works"
        rest = line[:m.start()] + " " + line[m.end("value"):]          # the value never vouches for itself
        out.append(Typed(base + start, base + start + len(value), rule, who, shown or _ACT_RE.search(rest) is not None, linked, keep,
                         m.groupdict().get("word", "").casefold() in ("clave", "pass", "pw", "p")))

    for m in _AFTER_RE.finditer(line):
        rest = line[:m.start()] + " \n " + line[m.end("value"):]
        add(m, "after", linked=m.group("link").strip() not in ("", "("), who=who_above or _WHO_RE.search(rest) is not None)
    for m in _SHORT_RE.finditer(line):
        add(m, "after", linked=False, who=True)
    for m in _BEFORE_RE.finditer(line):
        add(m, "before", linked=False, who=who_above or _WHO_RE.search(line[:m.start()]) is not None)
    if not _REMOTE_RE.search(line):
        urls = [m.span() for m in _URL_RE.finditer(line)] if "://" in line else []
        for m in _PAIR_RE.finditer(line):
            if any(a <= m.start("who") < b for a, b in urls):
                continue                # a connection string's own ``user:password@host``: the key rules read those
            if "@" in m.group("who") or not m.group("q") and _ACT_RE.search(line[:m.start("value")]):     # not ``folder / "name-2"``
                add(m, "pair", linked=False, who=True)
    m = _LONE_RE.match(line)
    if m and who_above:
        add(m, "alone", linked=False, who=True)
    return out


def after_who(line: str, above: Iterable[str]) -> bool:
    """A lone token on the line after who signs in: the cheap look for a line with no word on it."""
    return _LONE_RE.match(line) is not None and any(_WHO_LINE_RE.match(a) for a in above)


#: Nothing on a line without one of these: the cheap refusal for the caller's common path.
ANY_RE = re.compile(rf"{WORD}|@|\s/\s|\bp\s*[:=]", re.IGNORECASE)


def in_text(text: str) -> list[Typed]:
    """:func:`on_line` over a whole text, each line with the ones above it."""
    if not ANY_RE.search(text):
        return []
    out: list[Typed] = []
    above: list[str] = []
    at = 0
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        if ANY_RE.search(line) or (above and _LONE_RE.match(line)):
            out.extend(on_line(line, at, above))
        above = [*above[-1:], line]
        at += len(raw)
    return out
