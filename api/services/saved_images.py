"""A picture the person saved from their phone, with a reason (owner 2026-12-01: "send the screenshot to cicada with a
reason and that can get consolidated and searched too, same as we do with everything else").

A screenshot or a photo shared to Cicada is a **save**, read the way every save is (ruling 80: "if i save it already has
a reason"): the act of sharing is the person's, the picture's contents are not. This module is the one place that turns
what ``POST /capture/file`` received for a picture into that save's episode; ``capture_files`` still decides what bytes
are accepted and keeps them.

**Where each part lives.**

* The picture's bytes, as sent (never converted), and the small JPEG the phone made beside it (``preview``: at most
  :data:`PREVIEW_MAX_SIDE` a side, :data:`PREVIEW_MAX_BYTES`) live outside every bank, in ``capture_files``' store
  (``$CICADA_HOME/files/<bank>/<sha256>.<ext>`` and ``<sha256>.preview.jpg``), 0600, content-addressed. Pixels the scrub
  cannot clean never enter the bank (``capture_files``' rail), so no thumbnail is in the bank either.
* The bank holds one episode, a saved item's shape (``media_ingestor._episode_body``'s fields, then sections):
  ``## Why it was saved`` (the chips and words the person gave, ``saved_why``'s record and section), ``## User note``
  (a caption an older phone sent) and ``## Text in the picture`` (the words the phone read from it).

**Whose words.** The reason and the caption are the person's own (``evidence.PERSON_SECTIONS``). The text in the
picture is the picture's: a screenshot of a chat holds other people's messages, a post its author's, a page its site's.
It is never the person's, whatever "I" or "me" it says. ``authorship`` reads the episode as a save (``origin:
saved-image``), so every span outside the person's sections is ``page``; ``saved_reading`` tells Stage 1 so in words and
writes what it takes from those words as ``external:picture``, never the person's belief. Phone numbers in the text are
scrubbed like a chat's (``episode_scrub.PHONE_WRITERS``).

**Who read the text.** The phone, on the device, with Apple's own text recogniser (nothing is sent anywhere to read it);
the episode says so (``picture.text_by``). The backend never reads pixels (``image_decode`` stays the picture child's).

**Found by meaning.** ``image_index`` embeds the preview (else the original) as a ``saved`` picture, so a text query
finds it, and the episode's own words (the reason and the picture's text) are in the text indexes like any episode's.
No page is made for a picture (a save makes no page by itself, ruling 80); Sleep makes one only from what it reads.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from api.services import capture_files, evidence, saved_at, saved_why

ORIGIN = "saved-image"
WRITER = "saved-image"
#: The section the picture's own words live in: never one of the person's (``evidence.PERSON_SECTIONS``).
TEXT_HEADING = "## Text in the picture"
NOTE_HEADING = "## User note"
#: The most text kept from one picture: a phone screen of small print is about 3,000 characters.
MAX_TEXT_CHARS = 8_000
#: The phone's preview: a JPEG at most this many pixels on its long side and this many bytes.
PREVIEW_MAX_SIDE = 1600
PREVIEW_MAX_BYTES = 600 * 1024
PREVIEW_EXT = "preview.jpg"
#: Who read the text in the picture, as the client says: a short key, never a sentence.
_READER = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class PictureRefused(ValueError):
    """A part of a saved picture that is out of shape: ``status`` is the HTTP answer."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Why:
    answer: saved_why.Answer
    at: str | None


def parse_why(memory_path: Path, raw: str | None) -> Why | None:
    """The ``why`` form field (JSON ``{reasons?, text?, at?}``, the link save's shape) as a validated answer, ``None``
    when absent or empty, :class:`PictureRefused` (422) for anything else."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        body = json.loads(text)
    except ValueError:
        raise PictureRefused(422, "`why` must be JSON") from None
    if not isinstance(body, dict):
        raise PictureRefused(422, "`why` must be an object")
    reasons = body.get("reasons") or []
    words = body.get("text")
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        raise PictureRefused(422, "`why.reasons` must be a list of reason keys")
    if words is not None and not isinstance(words, str):
        raise PictureRefused(422, "`why.text` must be text")
    # 2026-12-05 — the taste ladder rides a picture's reason too (a picture is a design save on the phone's sheet).
    taste = {f: body.get(f) for f in saved_why.TASTE}
    if not all(v is None or (isinstance(v, list) and all(isinstance(x, str) for x in v)) for v in taste.values()):
        raise PictureRefused(422, "`why` taste rows must be lists of words")
    stance = body.get("stance")
    if stance is not None and not isinstance(stance, str):
        raise PictureRefused(422, "`why.stance` must be text")
    if not reasons and not (words or "").strip() and stance != "reject" and not any(taste.values()):
        return None
    try:
        answer = saved_why.validate(memory_path, reasons=reasons, project=None, text=words, stance=stance, **taste)
    except saved_why.SavedWhyError as e:
        raise PictureRefused(e.status, str(e)) from None
    # A phone's outbox never expires, so a reason said days ago keeps its time; one from a clock that runs ahead (or
    # unreadable) is ignored and dated by arrival, never a 422 the outbox could not fix (the link save's rule).
    return Why(answer, saved_at.capture_instant(body.get("at")))


def clean_text(raw: str | None) -> str:
    """The words the phone read from the picture: each line's whitespace collapsed, empty lines gone, at most
    :data:`MAX_TEXT_CHARS`. Line breaks stay: a chat's lines are separate messages."""
    lines = [" ".join(line.split()) for line in str(raw or "").splitlines()]
    text = "\n".join(line for line in lines if line)
    return text[:MAX_TEXT_CHARS].strip()


def text_reader(raw: str | None) -> str | None:
    key = (raw or "").strip().lower()
    return key if _READER.match(key) else None


def accept_preview(data: bytes | None) -> bytes | None:
    """The phone's preview, or ``None`` when none was sent. A JPEG within the bounds, else :class:`PictureRefused`."""
    from api.services import image_decode

    if not data:
        return None
    if len(data) > PREVIEW_MAX_BYTES or image_decode.sniff(data) != "jpg":
        raise PictureRefused(422, f"The preview must be a JPEG of at most {PREVIEW_MAX_BYTES // 1024} KB.")
    size = image_decode.dimensions(data)
    if size is None or max(size) > PREVIEW_MAX_SIDE:
        raise PictureRefused(422, f"The preview must be at most {PREVIEW_MAX_SIDE} pixels a side.")
    return data


def preview_path(memory_path, sha256: str) -> Path | None:
    """Where a picture's preview lives: beside its bytes, named by their hash only."""
    if not re.fullmatch(r"[0-9a-f]{64}", str(sha256 or "")):
        return None
    return capture_files.outside_root(memory_path) / f"{sha256}.{PREVIEW_EXT}"


def keep_preview(memory_path, sha256: str, data: bytes) -> Path:
    """Write the preview once (atomic, 0600), the way ``capture_files.keep`` writes the bytes."""
    import os

    path = preview_path(memory_path, sha256)
    assert path is not None
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == data:
        return path
    tmp = path.parent / f".{sha256}.preview.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def default_title(accepted: capture_files.Accepted) -> str:
    """A phone's screenshot is a PNG; a photo is a JPEG or a HEIC."""
    return "Screenshot" if accepted.sniffed == "png" else "Photo"


def body(*, title: str, name: str, saved_day: str, why: Why | None, said_at: str, caption: str | None,
         text: str) -> str:
    """The save's episode body: the record's fields, then the person's sections, then the picture's own words."""
    lines = [f"# {title}", "", "**Source:** picture", f"**Picture:** [image: {name}]", f"**Saved:** {saved_day}"]
    if why is not None:
        lines += ["", saved_why.HEADING, saved_why.render(why.answer, at=why.at or said_at, added_at=None)]
    note = (caption or "").strip()
    if note:
        lines += ["", NOTE_HEADING, note]
    if text:
        # A line of the picture that reads like a turn marker ("user: ...") is quoted, so it never reads as anyone's
        # turn (`evidence.quote_markers`, the attachment rule).
        lines += ["", TEXT_HEADING, evidence.quote_markers(text)]
    return "\n".join(lines) + "\n"


def frontmatter(*, accepted: capture_files.Accepted, name: str, saved_day: str, why: Why | None, said_at: str,
                via: str | None, caption: str | None, text: str, text_by: str | None, preview: bool) -> dict:
    """The save's own record: the file (never a path), the picture's parts, the reason, the day it was saved."""
    from api.services import history_index

    picture: dict = {"preview": preview}
    if text:
        picture["text_by"] = text_by or "device"
    extra = {"file": capture_files.record(accepted, name), "picture": picture, "saved_at": saved_day}
    if via:
        extra["via"] = via
    if why is not None:
        extra["saved_why"] = saved_why._record(why.answer, at=why.at or said_at, added_at=None, via=via)
    if (caption or "").strip():
        extra[history_index.NOTE_KEY] = True
    return extra


def is_saved_image(fm: dict | None) -> bool:
    return isinstance(fm, dict) and str(fm.get("origin") or "") == ORIGIN


def stored_original(memory_path, fm: dict) -> Path | None:
    """The picture's own bytes on this Mac, from the episode's record (``file.sha256`` and its type), else ``None``."""
    record = fm.get("file") if isinstance(fm.get("file"), dict) else {}
    ext = {mime: ext for _k, mime, ext in capture_files.TYPES.values()}.get(str(record.get("mime") or ""))
    path = capture_files.stored_path(memory_path, str(record.get("sha256") or ""), ext or "")
    return path if path is not None and path.is_file() else None


def stored_preview(memory_path, fm: dict) -> Path | None:
    record = fm.get("file") if isinstance(fm.get("file"), dict) else {}
    path = preview_path(memory_path, str(record.get("sha256") or ""))
    return path if path is not None and path.is_file() else None


def picture_path(episode_id: str) -> str:
    """The API path the app loads a saved picture from (the preview when one is kept, else the picture)."""
    return f"/capture/pictures/{episode_id}"
