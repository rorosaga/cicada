"""What an inbox question may say about itself: the one definition its writers and its reader share (G253).

Found live, 2026-12-11: an agent's decision with no options was saved with ``required_input: text``, a word the reader
does not know, so `GET /inbox` dropped it with a log line and nobody saw the question. (Two kinds had been lost the same
way before: the writer knew them, ``InboxKind`` did not.) So:

* **The values are the schema's** (``InboxKind``, ``RequiredInput``); nothing keeps a second list.
* **A new question that breaks them is not saved.** ``markdown_parser`` calls :func:`check` on every inbox file it
  creates, so the writer hears it at once, in a test or in the agent's reply.
* **One already saved still shows.** :func:`required_input` reads the old word as what it meant, and any other unknown one
  as what the question's kind and options ask for. No file is rewritten.
* **One that cannot be read at all is counted, not lost** (``inbox_service.unreadable``): ``GET /inbox/unreadable``, a
  line under the Inbox's questions, and one log line per version of the file.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

#: In `GET /inbox`'s ETag: what the same files are served as changed, so every client takes one 200.
SHAPE = "shape1"
#: Words older writers saved, and what they mean.
_MEANT = {"text": "freetext"}


class InboxShapeError(ValueError):
    """A question the inbox could not show; the message names the field and the values it takes."""


@lru_cache(maxsize=1)
def kinds() -> frozenset[str]:
    from api.models.schemas import InboxKind

    return frozenset(k.value for k in InboxKind)


@lru_cache(maxsize=1)
def inputs() -> frozenset[str]:
    from api.models.schemas import RequiredInput

    return frozenset(r.value for r in RequiredInput)


def _text(value) -> str:
    return str(getattr(value, "value", value) or "")


def is_item(path: Path) -> bool:
    """An open question's file: ``inbox/inbox-*.md`` (what was settled or decided lives in a folder below)."""
    return path.parent.name == "inbox" and path.name.startswith("inbox-") and path.suffix == ".md"


def check(frontmatter: dict) -> None:
    """Raise :class:`InboxShapeError` for a question the reader would refuse. A field left out is the reader's default."""
    for field, allowed in (("kind", kinds()), ("required_input", inputs())):
        value = _text((frontmatter or {}).get(field))
        if value and value not in allowed:
            raise InboxShapeError(f"Not saved: an inbox question's `{field}` is one of {', '.join(sorted(allowed))}.")


def required_input(frontmatter: dict, default: str) -> str:
    """What the question needs from the person. An unknown word never hides the question: a choice when it offers
    options, else ``default`` (its kind's own)."""
    stored = _text((frontmatter or {}).get("required_input"))
    stored = _MEANT.get(stored, stored)
    if not stored or stored in inputs():
        return stored or default
    return "choice" if (frontmatter or {}).get("options") else default
