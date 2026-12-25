"""Who is talking in a chat (G253, ruling 92, owner 2026-12-01): hashed marks, never words.

The owner's chats sit among sessions agents drive: a coordinator types a brief into a worker's terminal, a script runs
``claude -p``. Claude Code records each person turn's origin (``promptSource``: ``typed``, ``queued``, ``sdk``;
``turnOrigin``: ``human``, ``peer``, ``sdk``), but a prompt a terminal multiplexer types for an agent is recorded exactly
like the person typing. The one signal that needs no words is the SENDING agent's own transcript: its tool call holds the
text (``herdr agent prompt <name> "<text>"``, a heredoc, a file it wrote, a message tool).

So the capture keeps, for its own session only (G105: the transcript it already reads):

* ``prompt_sources`` — how many kept person turns came typed, headless (``sdk``) or from another session (``peer``);
* ``prompt_marks`` — one mark per kept typed person turn, in order;
* ``sent_marks`` — a mark of each long text this session's agent passed to a tool, the newest :data:`SENT_CAP`.

A mark is a salted hash of the text's first :data:`MARK_CHARS` folded characters (a paste's wrapper tag removed); a text
under :data:`MIN_CHARS` has none. The words of a tool call are never stored, logged or sent: only its marks. The salt is
per install (``CICADA_HOME``), so a mark means nothing outside it; a session another computer posts carries no marks.

Measured 2026-12-01 on the owner's last 7 days of local sessions (read-only, hashes only): 53 sessions; a chat is an
agent's when at least :data:`AGENT_SHARE` of its typed turns were sent by another session, or when it has no typed turn
and some headless or peer ones — 35 the owner's, 18 agents'. A templated prompt (a loop over agent names) has no
matching mark, so the person's own mark on a chat always wins (`chat_shelf`).
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import shlex
from pathlib import Path
from api.services import private_store

MARK_CHARS = 100
MIN_CHARS = 30
#: A long orchestrating session sent more than 1,500 texts in days and lost the oldest, so what it had typed into other
#: sessions read as the person's (2026-12-22).
SENT_CAP = 3000
PROMPT_CAP = 300
AGENT_SHARE = 0.3
#: The same by the turns `who_typed` marked, counted against every turn, short ones too: a chat the person leads can hold a
#: third of agents' messages (measured 2026-12-25), so here it takes half.
RECORD_SHARE = 0.5
SALT_FILE = "chat-mark-salt"
#: Claude Code's `promptSource` / `turnOrigin` values, by what they say of the turn's author.
HEADLESS = frozenset({"sdk"})
PEER = frozenset({"peer"})

_WRAP = re.compile(r"</?pasted_content[^>]*>")
_SPACE = re.compile(r"\s+")
_HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n\s*\1\b", re.S)
_salt_cache: dict[str, str] = {}


def fold(text: str) -> str:
    return _SPACE.sub(" ", _WRAP.sub(" ", str(text or ""))).strip().casefold()


def _salt(home: Path | None = None, *, create: bool = True) -> str | None:
    """This install's salt, made once (0600). ``None`` when it cannot be read or made: then no marks at all. ``create``
    False only reads it: an extraction that may be a dry run (an import's plan) never writes a file."""
    from api.services.auth import cicada_home

    home = Path(home) if home is not None else cicada_home()
    key = str(home)
    if key in _salt_cache:
        return _salt_cache[key]
    path = home / SALT_FILE
    try:
        if path.is_symlink():
            return None
        if path.is_file():
            value = path.read_text(encoding="utf-8").strip()
        elif not create:
            return None
        else:
            home.mkdir(parents=True, exist_ok=True)
            value = secrets.token_hex(16)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value)
    except FileExistsError:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not re.fullmatch(r"[0-9a-f]{32}", value or ""):
        return None
    _salt_cache[key] = value
    return value


def mark(text: str, salt: str | None) -> str | None:
    """The mark of one text, or ``None`` (too short, or no salt)."""
    folded = fold(text)
    if salt is None or len(folded) < MIN_CHARS:
        return None
    return hashlib.sha256(f"cicada-chat-mark\0{salt}\0{folded[:MARK_CHARS]}".encode("utf-8")).hexdigest()[:16]


def packed(text: str) -> str:
    """All of a text, its spacing aside: a terminal splits one sent message in the middle of a word."""
    return _SPACE.sub("", _WRAP.sub("", str(text or ""))).casefold()


def whole(text: str, salt: str | None) -> str | None:
    """A mark of ALL of a text (:func:`packed`), where :func:`mark` covers only its opening."""
    if salt is None or len(fold(text)) < MIN_CHARS:
        return None
    return hashlib.sha256(f"cicada-chat-whole\0{salt}\0{packed(text)}".encode("utf-8")).hexdigest()[:16]


#: Tools that read or patch a file: what they carry never reaches another session, and it filled the cap. ``Write`` stays: a
#: brief is often written to a file and sent from there.
_NOT_SENT = frozenset({"Read", "Edit", "MultiEdit", "NotebookEdit", "Grep", "Glob"})
#: A path, a flag or a pattern is no message.
_MIN_WORDS = 4
_NAMED = re.compile(r"\A-{0,2}[A-Za-z_][\w-]*=(?=.)", re.S)   # msg="…" or --message="…": the text is what follows


def _shell_words(command: str) -> list[str]:
    """A command's arguments as the program it runs gets them: without the ``;`` or ``)`` written against a quote, or the
    name a quoted text is assigned to, and with the ``$`` and backtick a double quote escapes."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    out = []
    for word in lex:
        word = _NAMED.sub("", word)
        out.append(word)
        if (plain := re.sub(r"\\([`$])", r"\1", word)) != word:
            out.append(plain)
    return out


def sent_texts(tool: str, payload) -> list[str]:
    """The texts a tool call passes on: a shell command's quoted arguments and heredoc bodies, any other tool's string
    inputs. Read to be hashed at once, never kept."""
    if not isinstance(payload, dict) or tool in _NOT_SENT:
        return []
    if tool == "Bash":
        command = str(payload.get("command") or "")
        out = [body for _tag, body in _HEREDOC.findall(command)]
        rest = _HEREDOC.sub(" ", command)
        try:
            out += _shell_words(rest)
        except ValueError:
            out += re.findall(r'"((?:[^"\\]|\\.){%d,})"' % MIN_CHARS, rest) + re.findall(r"'([^']{%d,})'" % MIN_CHARS, rest)
    else:
        out = [v for v in payload.values() if isinstance(v, str)]
    return [t for t in out if len(t) >= MIN_CHARS and len(t.split()) >= _MIN_WORDS]


def origin_of(line: dict) -> str:
    """``typed`` | ``headless`` | ``peer`` for a kept person line of a Claude Code transcript."""
    source = str(line.get("promptSource") or "")
    turn = str(line.get("turnOrigin") or "")
    kind = str((line.get("origin") or {}).get("kind") or "") if isinstance(line.get("origin"), dict) else ""
    if source in HEADLESS or turn in HEADLESS or line.get("entrypoint") == "sdk-cli":
        return "headless"
    if turn in PEER or kind in PEER:
        return "peer"
    return "typed"


def role(prompt_sources: dict | None, prompt_marks: list | None, sent_by_others: set[str], by_record: int = 0) -> str | None:
    """``agent`` | ``person`` for a session (``by_record``: how many of its turns `who_typed` marked as an agent's), or ``None`` when its capture carries no marks (an older capture, another
    computer's post): the list then calls it the person's."""
    sources = prompt_sources if isinstance(prompt_sources, dict) else {}
    marks = [m for m in (prompt_marks or []) if isinstance(m, str)]
    typed = int(sources.get("typed") or 0)
    if not sources and not marks:
        return None
    if typed == 0:
        return "agent" if int(sources.get("headless") or 0) + int(sources.get("peer") or 0) else None
    if by_record and by_record >= RECORD_SHARE * sum(int(v or 0) for v in sources.values()):
        return "agent"
    matched = sum(1 for m in marks if m in sent_by_others)
    return "agent" if marks and matched / max(len(marks), 1) >= AGENT_SHARE else "person"


#: The one backfill's stamp outside every bank: a bank's id once its earlier sessions were marked.
BACKFILL_FILE = "chat-marks-backfill.json"
MARK_KEYS = ("prompt_sources", "prompt_marks", "sent_marks")


def backfill(memory_path: Path, *, transcript_root: Path | None = None, commit: bool = True) -> dict:
    """Mark the Claude Code sessions captured before marks existed, once per bank, from the same transcripts capture
    reads (`transcript_capture.validate_transcript_path`: under the harness root, named by the session id). Writes only
    the three mark keys of each episode's frontmatter, never its body; commits them as Cicada. Engine-free; never
    raises. ``{"marked": n, "missing": n}``."""
    import json

    from api.services import (episode_ids, markdown_parser, session_stats, transcript_capture, transcript_extract,
                              write_admission)
    from api.services.auth import cicada_home

    memory_path = Path(memory_path)
    stamp = cicada_home() / BACKFILL_FILE
    try:
        done = json.loads(stamp.read_text(encoding="utf-8")) if stamp.is_file() else {}
    except (OSError, ValueError):
        done = {}
    key = str(memory_path.resolve())
    if done.get(key):
        return {"marked": 0, "missing": 0, "skipped": "done"}
    from api.services import replica_guard

    if replica_guard.blocks():
        return {"marked": 0, "missing": 0, "skipped": "this computer does not write the memory"}
    root = transcript_root or session_stats.transcripts_root()
    marked: list[str] = []
    missing = 0
    try:
        with write_admission.admitted(memory_path):
            for path in sorted(private_store.paths(private_store.folder(memory_path), "ep_*.md")):
                try:
                    parsed = markdown_parser.parse(path, ledger=False)
                except Exception:  # noqa: BLE001
                    continue
                fm = parsed.frontmatter
                sid = str(fm.get("session_id") or "")
                if (fm.get("harness") != "claude-code" or fm.get("capture_kind") != "transcript"
                        or any(k in fm for k in MARK_KEYS) or not fm.get("project_dir")
                        or not session_stats.is_uuid(sid)):
                    continue
                raw = root / session_stats.project_slug(str(fm["project_dir"])) / f"{sid}.jsonl"
                try:
                    source = (transcript_capture.validate_transcript_path("claude-code", sid, str(raw))
                              if transcript_root is None else raw)
                    with open(source, encoding="utf-8", errors="replace") as fh:
                        conv = transcript_extract.extract("claude-code", fh)
                except (OSError, transcript_capture.TranscriptRefused):
                    missing += 1
                    continue
                meta = {"prompt_sources": dict(sorted(conv.prompt_sources.items())) if conv.prompt_sources else None,
                        "prompt_marks": list(conv.prompt_marks) or None, "sent_marks": list(conv.sent_marks) or None}
                meta = {k: v for k, v in meta.items() if v}
                if not meta:
                    continue
                with episode_ids.episode_lock(path.parent):
                    fresh = markdown_parser.parse(path, ledger=False)
                    if any(k in fresh.frontmatter for k in MARK_KEYS):
                        continue
                    fm2 = transcript_capture.with_meta(dict(fresh.frontmatter), meta)   # the sidecar stays last
                    markdown_parser.write(path, fm2, fresh.body)
                marked.append(private_store.rel(path.stem))
            if commit and marked:
                from api.services import git_service
                from api.services.chat_follow import commit as commit_paths

                message = git_service.build_commit_message(
                    f"Chats marked by who is talking {__import__('datetime').date.today().isoformat()}",
                    [f"{p}: updated (trigger: cicada/chat-marks)" for p in marked], authors=["cicada"])
                commit_paths(memory_path, message, marked)
    except write_admission.SleepHolding:
        return {"marked": 0, "missing": missing, "skipped": "sleep is reading"}
    except Exception as exc:  # noqa: BLE001 — a backfill never fails the backend
        from loguru import logger

        logger.warning(f"chat_marks: backfill failed ({type(exc).__name__})")
        return {"marked": len(marked), "missing": missing, "failed": type(exc).__name__}
    done[key] = True
    try:
        stamp.write_text(json.dumps(done), encoding="utf-8")
    except OSError:
        pass
    return {"marked": len(marked), "missing": missing}
