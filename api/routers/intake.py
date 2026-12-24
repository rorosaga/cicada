"""One intake for every chat export (Track I T2 — design §9.1, spec decision 13).

Before this module there were two chat-import pipelines that disagreed
(design F3, R7 §1.2). ``POST /conversations/upload`` — the one the ``+`` sheet
and the upload overlay used — rejected zips, sent every ``.html`` (a Gemini
``MyActivity.html`` included) to the ChatGPT scraper, and never stamped
``origin``, so a Claude export imported there read "Unattributed" on the
Sources page and "Claude Code" in the Sleep queue. ``POST /banks/{name}/import``
stamped origins but read ONE zip member. Both are now thin shims over
:func:`import_bytes`, and the app talks to the routes below.

No LLM runs here (CLAUDE.md: nothing at capture time). The sniff stages
nothing — the G71 §4.3 contract ``/sources/upload?preview=true`` already
keeps: Confirm re-posts the same bytes, and nothing is cached between the two.
The vendor parsers stay in ``conversations.py``; this module decides which one
a file needs, and what the file holds besides (R-IA7, R-IA8).
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Query, Response, UploadFile
from loguru import logger
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import (
    BankImportDateRange,
    IntakeCounts,
    IntakeDelta,
    IntakeIgnored,
    IntakeImportResponse,
    IntakeJobRef,
    IntakeJobStatus,
    IntakeSniffResponse,
    IntakeTitle,
)
from api.routers import conversations as conv
from api.services import (bank_registry, claude_artifacts, demo_guard, episode_staging, import_choices, intake_jobs, media_ingestor,
                          notion_export, saved_exports)
from api.services import private_store, save_accounts

router = APIRouter()

#: Files every export carries that are not conversations (R-IA8). Reported by
#: name in ``ignored[]``; never parsed, never an error.
SKIPPED_MEMBERS: dict[str, str] = {
    "users.json": "account details, not conversations",
    "user.json": "account details, not conversations",
    "message_feedback.json": "ratings you gave replies, not conversations",
    "model_comparisons.json": "model comparisons, not conversations",
    "shared_conversations.json": "links you shared; the chats are in conversations.json",
    "login_history.json": "your sign-in history, not conversations",
    "ads.json": "ads settings, not conversations",
    "conversation_asset_file_names.json": "names of files attached to chats, not conversations",
    "library_files.json": "your file library's index, not conversations",
    "user_settings.json": "account settings, not conversations",
    "export_manifest.json": "the export's own manifest, not conversations",
}
CHAT_HTML = "chat.html"
CHAT_HTML_SKIP = "a viewer page with the same chats as conversations.json"
CHAT_HTML_REASON = ("This looks like ChatGPT's chat.html viewer. "
                    "Drop conversations.json or the whole .zip.")
OTHER_ACTIVITY = "Google activity for another product"
NOT_GEMINI_REASON = ("This is Google activity for another product. "
                     "Export only Gemini Apps from Takeout.")
NOT_A_CHAT_PAGE = "This page isn't a chat export Cicada can read."
EMPTY_ZIP_REASON = "This zip has no conversations Cicada can read."
#: 2026-11-06 — a file that is not whole, in words and with the way out. Never the parser's own message (G199): a
#: `Expecting value: line 1 column 1 (char 0)` tells a person nothing and may quote the file. The file the provider's
#: export needs to be is `conversations.json` (ChatGPT and Claude both), or the whole `.zip`.
CUT_SHORT_JSON_REASON = ("This file is damaged or was cut short. Download the export again, "
                         "then drop conversations.json or the whole .zip.")
UNKNOWN_JSON_REASON = "This isn't a chat export Cicada knows. Drop conversations.json, or the whole .zip."
BAD_ZIP_REASON = ("This zip is damaged or didn't finish downloading. "
                  "Download the export again, then drop the whole .zip.")
EMPTY_EXPORT_REASON = "Nothing in this file is a conversation."
#: G190: ChatGPT's ``file-<id>.dat`` members. Measured on an export's structure (2026-12-06, real values redacted): every
#: one is a picture (PNG or JPEG) a message points at (``image_asset_pointer``, ``metadata.attachments[].id``), and a
#: document the person attached is not in the export at all. The chat keeps each one's name and size (`turn_extras`);
#: the picture stays out of the bank ("Chat attachments show at view time; the bank keeps names only").
CHATGPT_ASSET = re.compile(r"^file[-_][A-Za-z0-9]{6,}")
#: Refusals the sniff never hands on to the saved-content parser (R-IA8). Both
#: pages are full of ``<a href>`` links, which ``media_ingestor``'s Netscape
#: parser would happily preview as bookmarks — a Search or YouTube activity
#: page would import the person's search history as "saved links".
FINAL_REFUSALS = frozenset({CHAT_HTML_REASON, NOT_GEMINI_REASON})
MAX_SNIFF_TITLES = 5000
#: Design §9.2: above this many episodes to WRITE (plan's create + update — not
#: the file's size, so a re-import that changes little stays instant).
BACKGROUND_THRESHOLD = 10

#: ``detect_source`` result -> (wire format, vendor, origin, counts key).
_JSON_SHAPES = {
    "anthropic": ("claude", "claude", "claude-export", "conversations"),
    "anthropic_memories": ("claude_memories", "claude", "claude-export", "memories"),
    "anthropic_projects": ("claude_projects", "claude", "claude-export", "projects"),
    "chatgpt": ("chatgpt", "chatgpt", "chatgpt-export", "conversations"),
}
#: Looked up at call time, so a test's monkeypatch of a parser still lands.
_JSON_PARSERS = {
    "anthropic": lambda data: conv.parse_anthropic_conversations(data),
    "anthropic_memories": lambda data: conv.parse_anthropic_memories(data),
    "anthropic_projects": lambda data: conv.parse_anthropic_projects(data),
    "chatgpt": lambda data: conv.parse_chatgpt_json(data),
}
#: The labels ``/conversations/upload`` always answered with (its ``source``).
_SOURCE_LABELS = {
    "claude": "Claude: Conversations",
    "claude_memories": "Claude: Memories",
    "claude_projects": "Claude: Projects",
    "chatgpt": "ChatGPT: Conversations",
    "gemini": "Gemini: Activity",
    "notion": "Notion: Pages",
    "claude_artifacts": "Claude: Artifacts",
}


@dataclass
class ParsedExport:
    """Everything one uploaded file holds, before anything is staged."""

    episodes: list[dict] = field(default_factory=list)
    format: str = "unknown"
    vendors: set[str] = field(default_factory=set)
    origins: set[str] = field(default_factory=set)
    members: list[str] = field(default_factory=list)
    ignored: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    #: Ruling 45 addendum: the projects a Claude export's ``projects.json`` names (``conv.claude_project_list``).
    claude_projects: list[dict] = field(default_factory=list)

    @property
    def vendor(self) -> str | None:
        return next(iter(self.vendors)) if len(self.vendors) == 1 else None

    @property
    def origin(self) -> str | None:
        return next(iter(self.origins)) if len(self.origins) == 1 else None

    def absorb(self, other: "ParsedExport") -> None:
        self.episodes += other.episodes
        self.members += other.members
        self.ignored += other.ignored
        self.warnings += other.warnings
        self.vendors |= other.vendors
        self.origins |= other.origins
        self.claude_projects += other.claude_projects
        for key, value in other.counts.items():
            self.counts[key] = self.counts.get(key, 0) + value
        if self.format == "unknown":
            self.format = other.format


def source_label(parsed: ParsedExport) -> str:
    return _SOURCE_LABELS.get(parsed.format, parsed.format)


def parse_export(content: bytes, filename: str, *, owner_names: tuple[str, ...] = ()) -> ParsedExport:
    """Detect and parse one file — a zip, a JSON export, a Takeout activity page —
    into episodes, every one stamped with its origin (R-IA7). Raises
    ``HTTPException(400, reason)``; the reason is written for the person (the
    panel shows it verbatim)."""
    path = filename or ""
    base = PurePosixPath(path).name
    low = base.lower()
    if low.endswith(".zip"):
        return _parse_zip(content, owner_names=owner_names)
    if low in SKIPPED_MEMBERS:
        return ParsedExport(ignored=[{"name": base, "reason": SKIPPED_MEMBERS[low]}])
    if low.endswith((".html", ".htm")):
        return _parse_html(content, path, base)
    if low.endswith(".json") or not low:
        return _parse_json(content, base)
    raise HTTPException(400, "Unsupported file format. Use .json, .html, or .zip")


def _is_activity_page(base: str, text: str) -> bool:
    """The heuristics ``parse_export_bytes`` always used to spot a Takeout page."""
    return "myactivity" in base.lower() or "mdl-typography" in text or "outer-cell" in text


#: Gemini, or Bard (its old name), as a word — Takeout localizes the product
#: title ("Gemini Apps", "Aplicaciones de Gemini") but keeps the brand.
_GEMINI_WORD = re.compile(r"\b(?:gemini|bard)\b", re.IGNORECASE)


def _product_titles(text: str) -> list[str]:
    """Each activity cell's product title — Takeout's
    ``div.header-cell > p.mdl-typography--title`` ("Gemini Apps", "Search",
    "YouTube")."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(text, "html.parser")
    return [p.get_text(" ", strip=True)
            for cell in soup.find_all("div", class_="header-cell")
            for p in cell.find_all("p", class_="mdl-typography--title")]


def _is_gemini_activity(path: str, text: str) -> bool:
    """Takeout's "My Activity" is per product, and the page says which in every
    cell's header. Decided by those titles — Gemini when most cells name it —
    never by a word anywhere in the page: a Search page whose one query was
    "gemini launch date" matched the old whole-text check and imported the
    person's search history as Gemini prompts, the thing ``FINAL_REFUSALS``
    exists to stop (Track I final review, findings 4 and 5). The path cannot
    say yes on its own either: the app uploads a dropped folder's files by name
    alone, so an unzipped Takeout never carries its folder (``_parse_zip`` uses
    the folder only to refuse early).

    Only a page with NO header cell falls back to its folder, then its text, as
    a word: a real Takeout page always has them, so a Search or YouTube page is
    always decided by its titles."""
    titles = _product_titles(text)
    if titles:
        return sum(1 for t in titles if _GEMINI_WORD.search(t)) * 2 > len(titles)
    parent = PurePosixPath(path).parent.name
    if parent and _GEMINI_WORD.search(parent):
        return True
    return bool(_GEMINI_WORD.search(text))


def _parse_html(content: bytes, path: str, base: str) -> ParsedExport:
    text = content.decode("utf-8", errors="replace")
    if base.lower() == CHAT_HTML:
        raise HTTPException(400, CHAT_HTML_REASON)
    if _is_activity_page(base, text):
        if not _is_gemini_activity(path, text):
            raise HTTPException(400, NOT_GEMINI_REASON)
        episodes = conv.parse_gemini_myactivity(text)
        return ParsedExport(episodes, "gemini", {"gemini"}, {"gemini-export"}, [base],
                            counts={"prompts": len(episodes)})
    episodes = conv._stamp_origin(conv._parse_chatgpt_html(text), "chatgpt-export")
    if not episodes:
        raise HTTPException(400, NOT_A_CHAT_PAGE)
    return ParsedExport(episodes, "chatgpt", {"chatgpt"}, {"chatgpt-export"}, [base],
                        counts={"conversations": len(episodes)})


def _parse_json(content: bytes, base: str) -> ParsedExport:
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.info(f"Intake: unreadable JSON ({type(e).__name__})")
        raise HTTPException(400, CUT_SHORT_JSON_REASON)
    if isinstance(data, dict) and (("prompt_template" in data and "uuid" in data)
                                   or "conversations_memory" in data or "memory_files" in data):
        # Claude's newer export writes one project per file (`projects/<name>.json`)
        # and its memories as one object (`memories/<account>.json`), where the
        # older one wrote a `projects.json` / `memories.json` list.
        data = [data]
    source = conv.detect_source(data, base)
    shape = _JSON_SHAPES.get(source)
    if shape is None:
        raise HTTPException(400, UNKNOWN_JSON_REASON)
    fmt, vendor, origin, key = shape
    episodes = conv._stamp_origin(_JSON_PARSERS[source](data), origin)
    projects = conv.claude_project_list(data) if source == "anthropic_projects" else []
    return ParsedExport(episodes, fmt, {vendor}, {origin}, [base or "export.json"],
                        counts={key: len(projects) if projects else len(episodes)}, claude_projects=projects)


def _account_of(data: bytes) -> str | None:
    """The one account an export's own account file names, by its email; nothing else in it is kept. None for a file that
    names nobody, or a team's."""
    try:
        body = json.loads(data)
        rows = body if isinstance(body, list) else [body]
        found = {str(r.get("email") or r.get("email_address") or "").strip().lower() for r in rows if isinstance(r, dict)}
    except (ValueError, UnicodeDecodeError):
        return None
    email = next(iter(found)) if len(found) == 1 else ""
    return email if re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,120}", email) else None


def _parse_zip(content: bytes, *, owner_names: tuple[str, ...] = ()) -> ParsedExport:
    """Every member a parser knows, not just the first (design §9.1 item 2; the
    G76-disclosed gap: a Claude zip's memories.json and projects.json were
    dropped because conversations.json won). Named extras go to ``ignored[]``;
    the rest (images, attachments) is one counted warning (R-IA8)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as e:
        logger.info(f"Intake: unreadable zip ({type(e).__name__})")
        raise HTTPException(400, BAD_ZIP_REASON)
    if notion_export.looks_like(zf):
        return _parse_notion(zf, owner_names)
    out = ParsedExport()
    others = 0
    pictures = 0
    artifacts: list[zipfile.ZipInfo] = []
    accounts: set[str | None] = set()
    for info in sorted(zf.infolist(), key=lambda i: i.filename):
        if info.is_dir():
            continue
        member = PurePosixPath(info.filename)
        base, low = member.name, member.name.lower()
        if base.startswith(".") or "__MACOSX" in member.parts:
            continue
        if low in SKIPPED_MEMBERS:
            out.ignored.append({"name": base, "reason": SKIPPED_MEMBERS[low]})
            if low in ("user.json", "users.json"):
                accounts |= {_account_of(zf.read(info))}
            continue
        if claude_artifacts.is_artifact_member(member.parts):
            # Claude's `frames` zip: `artifacts/<id>/artifact.json` and each version's files (G190), read as
            # documents below — never through the chat or saved-links parsers, which would read a page's links.
            artifacts.append(info)
            continue
        if len(member.parts) == 1 and CHATGPT_ASSET.match(base) and not low.endswith((".json", ".html", ".htm")):
            pictures += 1
            continue
        if low == CHAT_HTML:
            out.ignored.append({"name": base, "reason": CHAT_HTML_SKIP})
            continue
        if (low == "myactivity.html" and len(member.parts) > 1
                and not _GEMINI_WORD.search(member.parent.name)):
            # Takeout names each product's folder (`My Activity/Search/`), and a
            # Search or YouTube page can run to tens of megabytes: skipped here
            # unparsed. The folder only ever REFUSES — a page it lets through
            # is still decided by its own header titles below.
            out.ignored.append({"name": "/".join(member.parts[-2:]), "reason": OTHER_ACTIVITY})
            continue
        if not low.endswith((".json", ".html", ".htm")):
            others += 1
            continue
        try:
            part = parse_export(zf.read(info), info.filename)
        except HTTPException as exc:
            if low == "myactivity.html" and exc.detail == NOT_GEMINI_REASON:
                # Takeout's per-product activity (Search, YouTube…): named, not counted.
                out.ignored.append({"name": "/".join(member.parts[-2:]), "reason": OTHER_ACTIVITY})
            else:
                others += 1
            continue
        except Exception as exc:
            # Any member a parser chokes on — a stray `.json` holding `[1, 2]`
            # raised TypeError in `detect_source` and 500'd the whole export
            # (T2 review; Track I final review, finding 8) — is one more file
            # that isn't a conversation. The type only: a message could quote
            # the member's own text.
            logger.warning(f"Intake: skipped a zip member ({type(exc).__name__})")
            others += 1
            continue
        out.absorb(part)
    if artifacts:
        out.absorb(_parse_artifacts(zf, artifacts))
    if len(accounts) == 1 and (account := next(iter(accounts))) and out.origin in save_accounts.CHAT_ORIGINS:
        for episode in out.episodes:
            episode["account"] = account   # G291: whose export it is, as its own account file says
    if pictures:
        out.ignored.append({"name": "pictures",
                            "reason": f"{pictures} picture{'' if pictures == 1 else 's'} from your chats: each chat "
                                      "keeps its name and size, not the picture"})
    if not out.episodes and not out.members and not out.ignored:
        raise HTTPException(400, EMPTY_ZIP_REASON)
    if others == 1:
        out.warnings.append("1 other file in the zip isn't a conversation (images, attachments, settings).")
    elif others:
        out.warnings.append(f"{others} other files in the zip aren't conversations (images, attachments, settings).")
    return out


def _parse_artifacts(zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> ParsedExport:
    """G190: Claude's artifacts as documents (``claude_artifacts``), each one source, Claude's words."""
    parsed = claude_artifacts.parse(zf, infos)
    if not parsed.episodes:
        n = parsed.artifacts
        return ParsedExport(ignored=[{"name": "artifacts",
                                      "reason": f"{n} Claude artifact{'' if n == 1 else 's'} with no words to read"}])
    return ParsedExport(parsed.episodes, "claude_artifacts", {"claude"}, {"claude-export"}, ["artifacts"],
                        warnings=parsed.warnings, counts={"artifacts": parsed.artifacts - parsed.empty})


NOTION_EMPTY_REASON = "This Notion export has no page with words in it."


def _parse_notion(zf: zipfile.ZipFile, owner_names: tuple[str, ...] = ()) -> ParsedExport:
    """G219: a Notion Markdown & CSV export — its pages and database rows as documents (``notion_export``), a row
    another person created kept as theirs. Staged like a chat export: the same preview, the same delta, the stager."""
    try:
        parsed = notion_export.parse_zip(zf, owner_names)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not parsed.episodes:
        raise HTTPException(400, NOTION_EMPTY_REASON)
    return ParsedExport(parsed.episodes, "notion", {"notion"}, {notion_export.ORIGIN}, parsed.members,
                        warnings=parsed.warnings, counts={"pages": parsed.pages, "rows": parsed.rows})


# --- What staging WOULD do (R-IA5) --------------------------------------------


@dataclass
class StagePlan:
    create: list[dict] = field(default_factory=list)
    update: list[dict] = field(default_factory=list)
    skip: list[dict] = field(default_factory=list)
    #: skipped because the pre-Track-I Gemini parser already staged it (R-IA9)
    legacy: list[dict] = field(default_factory=list)


def plan(episodes: list[dict], memory_path: Path) -> StagePlan:
    """What ``conversations._stage_episodes`` WOULD do to ``memory_path``, writing
    nothing (design §9.1 item 1) — ``episode_staging.plan``, the stager's own
    loop run dry, so the preview and the write share one decision rule (same
    scrub, same scrubbed-or-legacy hash). This module used to mirror the rule
    and hashed the raw body, so any thread a scrub rule touched previewed as
    "grew" and staged as a skip (Track I final review, finding 1).

    The one thing layered on top is the Gemini ``legacy_hashes`` check (R-IA9):
    an episode the pre-Track-I parser staged is unchanged, and ``import_bytes``
    leaves it out of the write for the same reason."""
    episodes_dir = private_store.folder(memory_path)
    _, known = episode_staging.scan(episodes_dir)
    out = StagePlan()
    rest: list[dict] = []
    for ep in episodes:
        if known.intersection(ep.get("legacy_hashes") or ()):
            out.skip.append(ep)
            out.legacy.append(ep)
        else:
            rest.append(ep)
    dry = episode_staging.plan([episode_staging.draft_from_export(e) for e in rest], episodes_dir)
    bucket = {"created": out.create, "updated": out.update, "renamed": out.update, "skipped": out.skip}
    for ep, verdict in zip(rest, dry.verdicts, strict=True):
        bucket[verdict].append(ep)
    return out


# --- Import -------------------------------------------------------------------


@dataclass
class ImportResult:
    bank: str
    active: bool
    parsed: ParsedExport
    created: int = 0
    updated: int = 0
    skipped: int = 0
    date_from: str | None = None
    date_to: str | None = None
    #: ``(episodes to write, episodes dir)`` when ``defer`` handed a large write
    #: to the job runner instead of staging it here (R-IA12).
    pending: tuple[list[dict], Path] | None = None
    #: Unchanged conversations whose export carries extras (`turn_extras`): the job writes them beside their words,
    #: frontmatter only, after its own writes — counted in ``skipped`` already, never in the job's total.
    extras_only: list[dict] = field(default_factory=list)
    #: Ruling 45 addendum: what the job runs after staging (a Claude export's projects), given the stager's result.
    after: object = None


def resolve_target(settings: Settings, bank: str | None, *, scaffold: bool = True) -> tuple[str, Path, bool]:
    """``(name, dir, is_active)`` for ``bank`` (``None`` = the active bank). The
    sniff passes ``scaffold=False``: it must not create a directory either."""
    root = settings.memory_root
    registry = bank_registry.load_registry(root)
    active = bank_registry.active_bank_name(root)   # the request's pinned bank (G183(d))
    name = bank or active
    if name not in (registry.get("banks", {}) or {}):
        raise HTTPException(404, f"Unknown bank '{name}'")
    target = bank_registry.bank_dir(root, name)
    if demo_guard.is_demo(target):
        # G141 capture-side track (R-CS15): the TARGET bank decides, not the
        # active one — importing into your own memory while the demo is open
        # still works (`?bank=`), and nothing real is imported into the demo.
        # Checked before the scaffold, so a refusal creates nothing.
        raise HTTPException(409, demo_guard.REFUSAL)
    if scaffold:
        bank_registry.scaffold_bank(target, git_init=False)
    return name, target, name == active


def date_range(episodes: list[dict]) -> tuple[str | None, str | None]:
    dates = sorted(d for d in (e.get("original_date") for e in episodes) if d)
    return (dates[0], dates[-1]) if dates else (None, None)


def owner_names(target: Path, settings: Settings | None = None) -> tuple[str, ...]:
    """The bank owner's name, for an export that names its authors (a Notion row's "Created by"); empty when the bank
    has no owner page yet — never raises."""
    from api.services import owner_identity

    try:
        name = owner_identity.owner_name(target, settings)
    except Exception:  # noqa: BLE001 - no owner is no owner
        return ()
    return (name,) if name else ()


def import_bytes(content: bytes, filename: str, settings: Settings, *, bank: str | None = None,
                 defer: bool = False, since: str | None = None, exclude: set[str] | None = None) -> ImportResult:
    """Parse, plan, stage — the one import every route shares (R-IA10). With
    ``defer`` (only ``POST /intake/import``), a large write is handed back as
    ``pending`` for the job runner instead of staged here (R-IA12).

    ROR-126: before anything becomes an episode, the person's choice is applied — ``since`` (a start date) and
    ``exclude`` (the chats they deselected, which are remembered for this bank). With no ``exclude`` the chats left out
    of an earlier import stay out, whichever door the file comes through."""
    name, target, active = resolve_target(settings, bank)
    parsed = parse_export(content, filename, owner_names=owner_names(target, settings))
    if exclude is not None:
        import_choices.remember(target, (import_choices.key_for(e) for e in parsed.episodes), exclude)
    left_out = exclude if exclude is not None else import_choices.remembered(target)
    parsed.episodes = import_choices.select(parsed.episodes, since=import_choices.parse_since(since),
                                            deselected=left_out)
    date_from, date_to = date_range(parsed.episodes)
    staging = plan(parsed.episodes, target)
    legacy = {id(e) for e in staging.legacy}
    todo = [e for e in parsed.episodes if id(e) not in legacy]
    if defer and len(staging.create) + len(staging.update) > BACKGROUND_THRESHOLD:
        # Only what WILL be written goes to the job, in the parsers' own order
        # (ids mint per date in that order), so the job's `total` is the
        # preview's "Import N" (new + grew) and "Bringing in 180 of 379" never
        # counts past it. The unchanged rest is counted as skipped up front.
        writes = {id(e) for e in staging.create + staging.update}
        pending = [e for e in parsed.episodes if id(e) in writes]
        # An unchanged conversation whose export carries extras (attachments, generated images, code runs —
        # `turn_extras`) gets them in the job, after its writes, frontmatter only: its words did not move, so it
        # stays out of the job's count and the request returns as fast as before.
        extras_only = [e for e in staging.skip if id(e) not in legacy
                       and (e.get("account") or e.get("unsent") or any(m.get("extras") for m in e.get("messages") or []))]
        after = None
        if parsed.claude_projects:
            from api.services import provider_projects

            def after(staged, _projects=parsed.claude_projects, _target=target):
                provider_projects.after_import(_target, _projects, staged)
        return ImportResult(name, active, parsed, 0, 0, len(staging.skip), date_from, date_to,
                            pending=(pending, private_store.folder(target)), extras_only=extras_only, after=after)
    # `episode_staging.stage` holds its own process-wide lock (G114 ids).
    staged = conv._stage_export(todo, private_store.folder(target))
    created, updated, skipped = staged.as_tuple()
    if parsed.claude_projects:
        # Ruling 45 addendum: each project the person made in Claude makes or matches its page, after its knowledge
        # episode is staged (so the page can point at the instructions by span).
        from api.services import provider_projects

        if provider_projects.after_import(target, parsed.claude_projects, staged) == "deferred":
            parsed.warnings.append(provider_projects.DEFERRED)
    # G207: what this import wrote becomes recallable now; a small one is also read right away.
    from api.services import awake_read

    awake_read.after_import(target, list(staged.touched.values()), settings=settings)
    if not active and created + updated:
        # G87: staged into a bank Sleep does not read until someone switches to it.
        logger.warning(f"Import into NON-active bank '{name}': {created + updated} episode(s) staged")
    logger.info(f"Intake ({parsed.format}): {created} new, {updated} updated, {skipped + len(legacy)} unchanged")
    return ImportResult(name, active, parsed, created, updated, skipped + len(legacy), date_from, date_to)


def _import_response(result: ImportResult, job: intake_jobs.Job | None = None) -> IntakeImportResponse:
    return IntakeImportResponse(
        episodes_staged=result.created,
        episodes_updated=result.updated,
        duplicates_skipped=result.skipped,
        date_range=BankImportDateRange(**{"from": result.date_from, "to": result.date_to}),
        format=result.parsed.format,
        active=result.active,
        bank=result.bank,
        vendor=result.parsed.vendor,
        origin=result.parsed.origin,
        members=result.parsed.members,
        ignored=[IntakeIgnored(**i) for i in result.parsed.ignored],
        job=IntakeJobRef(id=job.id, total=job.total) if job else None,
    )


# --- Sniff (R-IA11) -----------------------------------------------------------


def _saved_sniff(content: bytes, filename: str, include_history: bool = False) -> IntakeSniffResponse | None:
    saved = media_ingestor.preview_upload(content, filename, include_history=include_history)
    if not saved.recognized:
        return None
    return IntakeSniffResponse(recognized=True, kind="saved", platform=saved.platform,
                               members=[PurePosixPath(filename or "").name], counts=IntakeCounts(items=saved.total),
                               warnings=saved.warnings, history_excluded=saved.history_excluded,
                               history_videos=saved.history_videos, history_days=saved.history_days)


def sniff_bytes(content: bytes, filename: str, settings: Settings, bank: str | None,
                include_history: bool = False) -> IntakeSniffResponse:
    if PurePosixPath((filename or "").replace("\\", "/")).name.lower() in saved_exports.YOUTUBE_HISTORY_FILES:
        # Takeout's watch history by itself (G71, 2026-10-16): never a chat, and its HTML must not reach the
        # Gemini reader's "another product" refusal — it is history the person may include.
        saved = _saved_sniff(content, filename, include_history)
        return saved or IntakeSniffResponse(recognized=False, reason=EMPTY_EXPORT_REASON)
    try:
        _, sniff_target, _ = resolve_target(settings, bank, scaffold=False)
        names = owner_names(sniff_target, settings)
    except HTTPException:
        names = ()      # an unknown or demo bank refuses below, where it always did
    try:
        parsed = parse_export(content, filename, owner_names=names)
    except HTTPException as exc:
        reason = str(exc.detail)
        if (reason == NOT_GEMINI_REASON and media_ingestor.is_takeout_activity_html(content)
                and media_ingestor.parse_youtube_history_html(content)):
            # The same page under another name (a browser's `watch-history (1).html`, a localized Takeout): the
            # chat reader said it is not Gemini, and its rows are YouTube watches — history the person may include.
            saved = _saved_sniff(content, filename, include_history)
            if saved is not None:
                return saved
        if reason not in FINAL_REFUSALS:
            saved = _saved_sniff(content, filename, include_history)
            if saved is not None:
                return saved
        return IntakeSniffResponse(recognized=False, reason=reason)
    if not parsed.episodes and (filename or "").lower().endswith(".zip"):
        # A platform archive the chat reader found no chat in, though it named
        # a member it skips (Takeout's per-product activity pages): its save
        # lists are still offered (``saved_exports``).
        saved = _saved_sniff(content, filename, include_history)
        if saved is not None:
            return saved
    if not parsed.episodes:
        return IntakeSniffResponse(
            recognized=False,
            ignored=[IntakeIgnored(**i) for i in parsed.ignored],
            reason=None if parsed.ignored else EMPTY_EXPORT_REASON,
            warnings=parsed.warnings,
        )
    _, target, _ = resolve_target(settings, bank, scaffold=False)
    staging = plan(parsed.episodes, target)
    date_from, date_to = date_range(parsed.episodes)
    # ROR-126: a chat left out of an earlier import into this bank is offered unticked and never counted as new.
    left_out = import_choices.remembered(target)
    status = {id(e): "new" for e in staging.create} | {id(e): "grown" for e in staging.update}
    titles = sorted(({"title": str(e.get("title") or "Untitled"), "date": e.get("original_date"),
                      "key": import_choices.key_for(e), "status": status.get(id(e), "unchanged"),
                      "deselected": import_choices.key_for(e) in left_out}
                     for e in parsed.episodes), key=lambda t: t["date"] or "", reverse=True)
    new_count = sum(1 for e in staging.create if import_choices.key_for(e) not in left_out)
    grown_count = sum(1 for e in staging.update if import_choices.key_for(e) not in left_out)
    return IntakeSniffResponse(
        recognized=True,
        kind="chat",
        vendor=parsed.vendor,
        origin=parsed.origin,
        members=parsed.members,
        ignored=[IntakeIgnored(**i) for i in parsed.ignored],
        counts=IntakeCounts(**parsed.counts),
        date_range=BankImportDateRange(**{"from": date_from, "to": date_to}),
        delta=IntakeDelta(new=new_count, grown=grown_count, unchanged=len(staging.skip)),
        titles=[IntakeTitle(**t) for t in titles[:MAX_SNIFF_TITLES]],
        titles_truncated=len(titles) > MAX_SNIFF_TITLES,
        warnings=parsed.warnings,
    )


@router.post("/intake/sniff", response_model=IntakeSniffResponse)
async def sniff(
    file: UploadFile,
    bank: str | None = Query(None, max_length=128),
    include_history: bool = Query(False),
    settings: Settings = Depends(get_settings),
) -> IntakeSniffResponse:
    """What a dropped file IS — vendor, counts, date range, new · grown · already
    here, the titles — staging nothing (G71 §4.3). Titles cross loopback to the
    one panel that asked and are never logged or stored. ``include_history``
    previews a saved-content file's watch history as the days it becomes."""
    content = await file.read()
    return await run_in_threadpool(sniff_bytes, content, file.filename or "", settings, bank, include_history)


@router.post("/intake/import", response_model=IntakeImportResponse)
async def import_file(
    file: UploadFile,
    response: Response,
    background_tasks: BackgroundTasks,
    bank: str | None = Query(None, max_length=128),
    since: str | None = Form(None, max_length=10),
    exclude: str | None = Form(None, max_length=4_000_000),
    settings: Settings = Depends(get_settings),
) -> IntakeImportResponse:
    """Stage a chat export into ``bank`` (default: the active one). Chat only —
    a saved-content file commits through ``/sources/upload`` (R-IA32). More than
    ``BACKGROUND_THRESHOLD`` episodes to write: 202 + ``job``.

    ROR-126: ``since`` (``YYYY-MM-DD``) and ``exclude`` (a JSON list of the ``key`` the sniff gave each deselected
    chat) are the person's choice, applied before anything is staged; ``exclude`` is remembered for the bank."""
    content = await file.read()
    try:
        left_out = {str(k) for k in json.loads(exclude)} if exclude else None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "exclude must be a JSON list of chat keys") from exc
    result = await run_in_threadpool(import_bytes, content, file.filename or "", settings, bank=bank, defer=True,
                                     since=since, exclude=left_out)
    if result.pending is None:
        return _import_response(result)
    todo, episodes_dir = result.pending
    job = intake_jobs.start(len(todo), already_skipped=result.skipped)
    background_tasks.add_task(intake_jobs.run, job.id, todo, episodes_dir, extras_only=result.extras_only,
                              after=result.after)
    response.status_code = 202
    return _import_response(result, job=job)


@router.get("/intake/jobs/{job_id}", response_model=IntakeJobStatus)
async def intake_job(job_id: str) -> IntakeJobStatus:
    """A job's counter for the panel that started it (R-IA12). 404 when
    unknown — never started, pruned an hour after it finished, or lost to a
    backend restart (the episodes it wrote are not)."""
    job = intake_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "unknown job")
    return IntakeJobStatus(id=job.id, total=job.total, staged=job.staged, created=job.created,
                           updated=job.updated, skipped=job.skipped, done=job.done, error=job.error)
