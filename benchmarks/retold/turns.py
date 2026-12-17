"""The messages the person typed to an assistant, from conversations already captured in the bank (G274).

Only episodes are read, never a harness's transcript. A chat with another person is not one; a session an agent drove
(``chat_marks.role``) and a single message another session's agent sent are left out, with the harness's own text, pasted
blocks and quoted lines: none of that is the person explaining something.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from api.services import chat_marks, evidence
from api.services.transcript_extract import CLAUDE_HARNESS_TAGS, CODE_OMITTED, CODEX_HARNESS_TAGS

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_PASTE = re.compile(r"<pasted_content\b[^>]*>.*?(?:</pasted_content[^>]*>|\Z)", re.S)
_TAGS = "|".join(sorted(re.escape(t) for t in CLAUDE_HARNESS_TAGS | CODEX_HARNESS_TAGS))
_HARNESS = re.compile(rf"<({_TAGS})\b[^>]*>.*?(?:</\1>|\Z)", re.S)
#: A longer message is read in pieces this size, so nothing a long dictation says is skipped.
PIECE_CHARS = 4_000
MIN_WORDS = 4
BEFORE_CHARS = 400
EXPORTS = {"chatgpt": "chatgpt", "claude": "claude"}


@dataclass
class Turn:
    episode: str
    number: int                          #: the turn in its conversation, from 1
    when: int                            #: epoch seconds
    timed: bool                          #: the turn has its own time, not only its conversation's
    assistant: str
    session: str | None
    text: str
    before: str = ""                     #: the end of what the assistant had just said
    piece: int = 0

    @property
    def key(self) -> str:
        return f"{self.episode}#{self.number}" + (f".{self.piece}" if self.piece else "")


@dataclass
class Count:
    """What was left out and why: the denominator has to be checkable."""

    left_out: dict[str, int] = field(default_factory=dict)

    def add(self, why: str, n: int = 1) -> None:
        self.left_out[why] = self.left_out.get(why, 0) + n


def assistant_of(fm: dict) -> str | None:
    """The assistant on the other side, or ``None`` when the conversation isn't the person talking to one."""
    if fm.get("evidence_kind") or fm.get("deleted"):      # an agent's own note, a page, a save
        return None
    if fm.get("capture_kind") == "transcript":
        return str(fm.get("harness") or "unknown")
    if isinstance(fm.get("relay"), dict):
        return str(fm.get("harness") or fm.get("source") or "unknown")
    corr = fm.get("correspondent")
    if isinstance(corr, dict):
        return "texted-agent" if corr.get("kind") == "agent" else None
    return EXPORTS.get(str(fm.get("source") or ""))


def own_words(text: str) -> str:
    """The message without what the person did not write: pastes, the harness's text, quoted lines, code."""
    text = _HARNESS.sub(" ", _PASTE.sub(" ", text)).replace(CODE_OMITTED, " ")
    lines = [ln for ln in text.split("\n") if not ln.lstrip().startswith(">")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def seconds(value) -> int | None:
    try:
        return int(datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).astimezone().timestamp())
    except ValueError:
        return None


def pieces(text: str) -> list[str]:
    out, rest = [], text
    while len(rest) > PIECE_CHARS:
        cut = max(rest.rfind(sep, PIECE_CHARS // 2, PIECE_CHARS) for sep in ("\n", ". ", " "))
        cut = cut if cut > 0 else PIECE_CHARS
        out.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    return [p for p in out + [rest] if p]


def read(bank: Path, *, since: int = 0, until: int | None = None) -> tuple[list[Turn], Count]:
    """The person's messages to assistants in ``[since, until)``, oldest first, and what was left out."""
    parsed, count = [], Count()
    for path in sorted((Path(bank) / "episodes").glob("ep_*.md")):
        raw = path.read_text(encoding="utf-8", errors="replace")
        m = _FM.match(raw)
        if not m or not re.search(r"^(harness|correspondent|source: '?\"?(chatgpt|claude)\b)", m[1], re.M):
            continue
        try:
            fm = yaml.load(m[1], Loader=_LOADER) or {}  # noqa: S506 — a SAFE loader
        except yaml.YAMLError:
            count.add("unreadable header")
            continue
        who = assistant_of(fm)
        if who:
            parsed.append((path.stem, fm, raw[m.end():].lstrip("\n"), who))
    sent = {str(fm.get("session_id") or ep): set(fm.get("sent_marks") or []) for ep, fm, _b, _w in parsed}
    out: list[Turn] = []
    for ep, fm, body, who in parsed:
        me = str(fm.get("session_id") or ep)
        others = set().union(*(v for k, v in sent.items() if k != me)) if fm.get("prompt_marks") else set()
        stamps = evidence.turn_stamps(fm)
        turns = [t for t in evidence.turns(body, stamps=stamps) if t.role != evidence.GAP_KIND]
        mine = [t for t in turns if t.role == "user"]
        if chat_marks.role(fm.get("prompt_sources"), fm.get("prompt_marks"), others) == "agent":
            count.add("a session an agent drove", len(mine))
            continue
        # The marks follow the typed turns long enough to have one, in order; when the two counts agree, each turn has its own.
        long_enough = [t.start for t in mine if len(chat_marks.fold(body[t.content_start:t.end])) >= chat_marks.MIN_CHARS]
        marks = list(fm.get("prompt_marks") or [])
        mark = dict(zip(long_enough, marks)) if len(marks) == len(long_enough) else {}
        before = ""
        for number, t in enumerate(turns, 1):
            text = body[t.content_start:t.end].strip()
            if t.role != "user":
                before = text[-BEFORE_CHARS:]
                continue
            stamp = seconds((stamps.get(t.start) or {}).get("ts"))
            when = stamp if stamp is not None else seconds(fm.get("timestamp"))
            if when is None:
                count.add("no time")
            elif when < since or (until is not None and when >= until):
                count.add("outside the window")
            elif mark.get(t.start) in others and t.start in mark:
                count.add("a message an agent sent")
            elif len((words := own_words(text)).split()) < MIN_WORDS:
                count.add(f"under {MIN_WORDS} words of the person's own")
            else:
                for i, piece in enumerate(pieces(words)):
                    out.append(Turn(ep, number, when, stamp is not None, who, fm.get("session_id"), piece, before, i))
    return sorted(out, key=lambda t: (t.when, t.key)), count
