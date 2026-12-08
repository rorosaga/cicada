"""A title as every list shows it (G235, owner 2026-11-04 "hold back secrets").

A capture's title is its first line, so it can be the line that holds a password. The engines never read the value
(ruling 60, `sensitive_hold`); this keeps it out of every list, Find, the notch, a page's sources, the phone and an agent's
door too. Read from the title alone, as the record says whose words it is, so a list costs no body read. The stored title
is never changed: the person still finds the conversation by its other words and opens it whole. Kept apart from
`sensitive_flags` so a read model can use it without that module's writers."""
from __future__ import annotations

import functools
import re

from loguru import logger

from api.services import authorship, evidence, sensitive_text
from api.services.sensitive_text import Hit

#: Where a value was. The review's rows show the same.
DOTS = "•••"
#: What stands in for a title that was nothing but a value.
STAND_IN = "A conversation"
_CUT_RE = re.compile(r"(?:…|\.\.\.)\s*$")
#: Letters, a digit and a symbol: what a value cut short by a title's length is completed with, to ask whether the
#: detector would read the place it stands as a value's. Never shown; the cut part is dotted out, never this.
_CUT_PROBE = "x9Q#"
#: The episode frontmatter key `sensitive_flags` keeps its record under.
_KEY = "sensitive"


#: A title cut by its length that speaks of a secret in any of the detector's kinds: the detector's own words, and the
#: ones a card, a key or an ID goes by, and a connection string's password.
_SECRETISH_RE = re.compile(
    r"\b(?:card|tarjeta|cart[aã]o|carte|visa|master\s?card|amex|cvv|cvc|social|ssn|nie|nif|id|key|token|secret|bearer|"
    r"seed|mnemonic|semilla|wallet)\b|SECRET|_KEY|TOKEN|PASSWORD|://[^\s:/@]*:|(?<![A-Za-z0-9])(?:sk|ghp|gho|github_pat|"
    r"glpat|npm|hf|xox[abopr]|AKIA|AIza|eyJ)[-_.]?", re.IGNORECASE)
#: The token a cut ended inside, with the groups before it ("4916 3385", "ES76 2077 0024").
_CUT_TOKEN_RE = re.compile(r"(?:(?<=\s)|^)((?:[A-Za-z]{0,2}\d[A-Za-z0-9]{0,5}[ -])*\S+)$")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_IBAN_START_RE = re.compile(r"^[A-Z]{2}\d{2}[ -]?[A-Z0-9]{2,}")
_ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|KEY|TOKEN)[A-Z0-9_]*=")
_VENDOR_START_RE = re.compile(r"^(?:sk-|gh[pousr]_|github_pat_|glpat-|npm_|hf_|xox[abopr]|AKIA|AIza|eyJ|[sr]k_live_|SG\.|xai-|gsk_|pplx-)")


def _cut_value(stem: str, harness: bool, override: str | None) -> tuple[int, str] | None:
    """Where the value a cut title kept part of starts, and its kind, or ``None``. Nothing checks half a value, so:
    the detector asked of the place the cut token stands, completed (a password stated, a key named), unless the part
    kept begins a word that describes passwords; a long number or an IBAN's opening, whatever the title says; and in a title that speaks of
    a secret (the person's own line only), what follows a ``=`` or ``:`` (a key's line) or a token with a digit, never
    one that reads as code."""
    tail = stem.rstrip()
    m = _CUT_TOKEN_RE.search(tail)
    if m is None:
        return None
    token, start = m.group(1), m.start(1)
    while " " in token and not any(c.isdigit() for c in token.split(" ", 1)[0]):
        cut = token.find(" ") + 1                   # an opening word is no group
        token, start = token[cut:], start + cut
    if "@" in token and "://" in token:
        return None                     # a connection string cut in its host: its password was whole, and read whole
    for h in sensitive_text.find(tail + _CUT_PROBE, harness=harness, override=override):
        kept = tail[h.start:]
        if (h.end == len(tail) + len(_CUT_PROBE) and h.start < len(tail) and not _a_word_begun(kept)
                and (h.sure or not kept.isalpha())):
            return h.start, h.kind
    digits = sum(c.isdigit() for c in token)
    compact = re.sub(r"[ -]", "", token)
    if (((digits >= 8 and digits * 2 >= len(compact)) or (_IBAN_START_RE.match(token) and digits >= 4))
            and "_" not in token and not _DAY_RE.search(token) and not _a_word_begun(token)):
        return start, "bank"
    if not (sensitive_text.speaks_of_a_secret(tail) or _SECRETISH_RE.search(tail)):
        return None
    if harness or override:
        # A session's or an agent's line: only shapes, as the detector reads its code: an env line naming a secret, a
        # vendor's prefix.
        env = _ENV_NAME_RE.match(token)
        if env:
            return (start + env.end(), "key") if len(token) > env.end() else None
        return (start, "key") if _VENDOR_START_RE.match(token) and digits and not _a_word_begun(token) else None
    k = max(token.rfind("="), token.rfind(":"))
    if k >= 0:
        rest = token[k + 1:]
        if not rest or sensitive_text._CODE_CHARS_RE.search(rest) or "." in rest:
            return None
        return (start + k + 1, "key") if any(c.isdigit() for c in rest) or len(rest) >= 8 else None
    return (start, "key") if digits and not _a_word_begun(token) else None


def _a_word_begun(part: str) -> bool:
    """Is what a cut kept the start of something other than a value: a word that describes passwords ("req" of
    "required"), a password manager's name ("1Pa"), code (``os.envir``, ``PASSWORD_``), a placeholder or a model's
    name (``sk-kogptv2-k``)? Then it shows."""
    low = part.casefold()
    if any(w.startswith(low) for w in sensitive_text._PASSWORD_MANAGERS):
        return True
    if "." in part or sensitive_text._CODE_CHARS_RE.search(part) or re.fullmatch(r"[A-Z0-9_]+_[A-Z0-9_]*", part):
        return True
    if low.startswith("sk-") and part == low and part.count("-") >= 2:
        return True
    if sensitive_text._PLACEHOLDER_VALUE_RE.match(part):
        return True
    if not part.isalpha():
        return False
    return any(w.startswith(low) for w in sensitive_text._NOT_A_VALUE | sensitive_text._CODE_VALUE)


@functools.lru_cache(maxsize=32768)
def _shown(title: str, harness: bool, override: str | None, kept: tuple[tuple[str, int], ...]) -> str:
    if (sensitive_text._ANY_RE.search(title) is None and title.count(" ") < 11 and _SECRETISH_RE.search(title) is None):
        return title                    # nothing any kind could read, and too few words for a phrase: most titles
    hits = sensitive_text.find(title, harness=harness, override=override)
    cut = _CUT_RE.search(title)
    if cut is not None:
        stem = title[:cut.start()]
        end = len(stem.rstrip())
        # A word the cut began ("expi" of "expired") is that word, however the title alone reads it.
        hits = [h for h in hits if not (h.end == end and _a_word_begun(title[h.start:h.end]))]
        got = _cut_value(stem, harness, override)
        if got is not None and not any(h.start <= got[0] < h.end for h in hits):
            hits = [*hits, Hit(got[1], got[0], len(stem.rstrip()))]
    if kept and hits:
        left = dict(kept)
        counts: dict[str, int] = {}
        for h in hits:
            counts[h.kind] = counts.get(h.kind, 0) + 1
        hits = [h for h in hits if counts[h.kind] > left.get(h.kind, 0)]    # what the person left shows
    if not hits:
        return title
    shown = sensitive_text.replace_hits(title, hits, DOTS)
    return shown if shown.replace(DOTS, "").strip(" ….:") else STAND_IN


def title_shown(title, fm: dict | None = None):
    """``title`` with any value it holds dotted out, and a value its length cut short too. ``fm``: the record it is the
    title of, which says whose words it is (a save's title is a page's own words, never read) and what the person left
    (``Leave it``), which shows. Anything that is not a non-empty string comes back as it was. Never raises."""
    if not isinstance(title, str) or not title.strip():
        return title
    fm = fm if isinstance(fm, dict) else {}
    override = authorship.of(fm)
    if override == evidence.SAVE_KIND:
        return title
    record = fm.get(_KEY) if isinstance(fm.get(_KEY), dict) else {}
    kept = record.get("kept")
    try:
        kept_key = tuple(sorted((str(k), int(v or 0)) for k, v in kept.items())) if isinstance(kept, dict) else ()
        harness = bool(fm.get("harness") or fm.get("capture_kind") == "transcript")
        return _shown(title, harness, override, kept_key)
    except Exception as exc:  # noqa: BLE001 - a list never fails for this; it shows the stand-in instead
        logger.warning(f"Sensitive title check failed: {type(exc).__name__}")
        return STAND_IN
