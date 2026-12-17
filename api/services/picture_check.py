"""Whether a phone picture he tagged may become a Look (G191, owner 2026-12-05 evening, an amendment to the Looks ruling).

A picture is copied into the bank as a look only after this check passes. **No model**: it reads the words the phone
recognised on the device (``## Text in the picture``, ``picture.text_by: vision``) with the detector Sleep already uses
(``sensitive_text``), plus three shapes a design picture does not have, so a screenshot of a **chat**, an **email** or a
**number** stays out. It errs toward staying out: a look he wanted and lost can be dropped in by hand on the Looks page;
a chat copied into the bank cannot be taken back from git.

* ``sensitive``: the detector finds a password or a key.
* ``number``: a card, an account or an ID the detector validates, a phone number (the scrub has usually taken it out
  of the stored words already: its mark counts), or a long run of digits. Prices and
  years are not numbers in this sense.
* ``chat``: three or more clock times, or a chat app's own words beside one.
* ``email``: two mail header lines, or one that carries an address.

A picture the phone read no words from has nothing to check and passes: the phone sends words only when it found some.
Nothing here returns or logs the words; the answer is one key. ``MESSAGES`` is what the save's own card tells him."""
from __future__ import annotations

import re

from api.services import episode_scrub, sensitive_text

CHAT, EMAIL, NUMBER, SENSITIVE, COPY = "chat", "email", "number", "sensitive", "copy"

#: The sentence the save's own card says, plainly (DESIGN_RULES: no provider named, no jargon).
MESSAGES = {
    CHAT: "This looks like a chat, so it stays out of your Looks.",
    EMAIL: "This looks like an email, so it stays out of your Looks.",
    NUMBER: "This shows a number (a card, an account, an ID or a phone), so it stays out of your Looks.",
    SENSITIVE: "This may show a password or a key, so it stays out of your Looks.",
    COPY: "This picture could not be copied into your Looks.",
}

_TIME = re.compile(r"(?<![\d:.])(?:[01]?\d|2[0-3])[:.][0-5]\d(?:\s?[ap]\.?m\.?)?(?![\d:.]\d)", re.I)
_CHAT_WORDS = re.compile(r"\b(?:delivered|imessage|whatsapp|telegram|last seen|typing\.\.\.|type a message|"
                         r"message\.\.\.|online|you:|read \d|seen \d|today|yesterday|hoy|ayer|escribe un mensaje)\b",
                         re.I)
_HEADER = re.compile(r"^\s*(?:from|to|cc|bcc|subject|sent|date|de|para|asunto|enviado)\s*:\s*(.*)$", re.I)
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITS = re.compile(r"(?<![\w.])\+?\d(?:[\d\s().-]{7,}\d)(?![\w])")


def _digits_run(line: str) -> bool:
    for m in _DIGITS.finditer(line):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) >= 9 and not re.fullmatch(r"(?:19|20)\d{2}(?:[-./ ]\d{1,2}){2}", m.group(0).strip()):
            return True
    return False


def kept_out(text: str) -> str | None:
    """The key of why these words (a picture's own, as the phone read them) keep it out of the Looks, else None."""
    text = str(text or "")
    if not text.strip():
        return None
    if episode_scrub.REDACTED in text:
        return NUMBER   # the scrub took a phone number or a secret out on the way in: the picture showed one
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    hits = sensitive_text.find(text)
    if any(h.kind in (sensitive_text.PASSWORD, sensitive_text.KEY) for h in hits):
        return SENSITIVE
    if any(h.kind in (sensitive_text.CARD, sensitive_text.BANK, sensitive_text.ID) for h in hits):
        return NUMBER
    if any(_digits_run(ln) for ln in lines):
        return NUMBER
    headers = [_HEADER.match(ln) for ln in lines]
    headers = [m for m in headers if m]
    if len(headers) >= 2 or any(_ADDRESS.search(m.group(1)) for m in headers):
        return EMAIL
    times = sum(len(_TIME.findall(ln)) for ln in lines)
    if times >= 3 or (times >= 1 and _CHAT_WORDS.search(text)):
        return CHAT
    return None


def look_of(memory_path, episode_id: str) -> dict | None:
    """What became of a tagged picture as a Look, for its own card (``save_looks.status``); never raises."""
    from api.services import save_looks

    try:
        return save_looks.status(memory_path, episode_id)
    except Exception:  # noqa: BLE001 — a card never fails for a note
        return None


def strip_jpeg_metadata(data: bytes) -> bytes:
    """The JPEG without its EXIF, XMP and other application segments (where it was taken stays on the phone's copy,
    outside the bank). Anything that does not parse as a JPEG is returned as it came."""
    if data[:3] != b"\xff\xd8\xff":
        return data
    out = bytearray(b"\xff\xd8")
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return data
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker == 0xDA:                       # start of scan: the rest is the picture
            out += data[i:]
            return bytes(out)
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if length < 2 or i + 2 + length > len(data):
            return data
        segment = data[i:i + 2 + length]
        if marker == 0xE1 or 0xE3 <= marker <= 0xEF or marker == 0xFE:
            pass                                 # EXIF, XMP, other application segments, comments: gone
        else:                                    # JFIF and the colour profile stay
            out += segment
        i += 2 + length
    return data
