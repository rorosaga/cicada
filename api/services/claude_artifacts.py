"""G190: Claude's artifacts, from the export's ``frames`` zip, as documents.

An artifact is often the most durable thing a chat produced: the document, page or deck Claude wrote for the person.
The export puts them in their own zip (``frames-000.zip``), apart from ``conversations.json``. Measured on the export's
structure (key names and counts only, real values redacted), 2026-12-06:

* ``artifacts/<id>/artifact.json`` holds ``id``, ``kind``, ``owner_account``, ``visibility``, ``updated_at``,
  ``active_version`` and ``versions: [{id, title, description, created_at}]``. **No conversation id.** A chat names an
  artifact only when Claude published it from that chat (an ``Artifact`` tool result's ``artifact_id``), and that
  chat sits in a different zip of the same export: 1 of 13 artifacts was named that way, 4 more by a pasted link.
  So an artifact is its own document, never evidence on a chat it cannot be tied to; its id rides the frontmatter
  for a later join.
* A version is a single page (``versions/<vid>.html``) or a folder (``versions/<vid>/``) with a manifest
  (``versions/<vid>.files.json``: path, mime, size, sha256). A folder holds the artifact's own words (``<name>.md``
  at its top, pages under ``project/``) and its TYPE's files (``artifact-type/``: the runtime, styles, a reference
  guide): a third of the zip, and never the person's or the agent's work for them.
* ``active_version`` is not always the last one listed (8 of 13 were): the active one is what the person sees, so
  it is the one read. One artifact is one source (``claude-artifact:<id>``); a later export whose artifact changed is
  a revision of the same episode, the G20 delta rule, never a second episode.

No model and no fetch: text is taken from the zip's bytes (``.md``/``.txt`` as written, a page's visible text). The
words are Claude's, so the episode is marked ``evidence_kind: assistant`` (never the person's own). Staged like every
export through ``episode_staging`` (the stager scrubs); a long artifact splits on its H2s like a watched file.
"""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath

from api.services import episode_ids, folder_source

SOURCE = "claude_artifact"
SOURCE_PREFIX = "claude-artifact:"
#: One file is read at most this large; the largest page measured was 3.4 MB, most of it inline script.
MAX_MEMBER_BYTES = 4 * 1024 * 1024
#: An artifact's text, all its files together, before the H2 split; past it the rest is cut and said.
MAX_ARTIFACT_CHARS = 400_000
TITLE_CAP = 120
_TEXT_SUFFIXES = (".md", ".markdown", ".txt")
_PAGE_SUFFIXES = (".html", ".htm")


@dataclass
class ParsedArtifacts:
    episodes: list[dict] = field(default_factory=list)
    artifacts: int = 0
    #: artifacts with nothing readable (a page of script only, an unreadable manifest)
    empty: int = 0
    warnings: list[str] = field(default_factory=list)


def is_artifact_member(parts: tuple[str, ...]) -> bool:
    return len(parts) > 2 and parts[0] == "artifacts"


def _page_text(raw: bytes) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw.decode("utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "svg", "head"]):
        tag.decompose()
    lines = (" ".join(line.split()) for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def _read(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes | None:
    return None if info.file_size > MAX_MEMBER_BYTES else zf.read(info)


def _version_files(members: dict[str, zipfile.ZipInfo], vid: str) -> list[tuple[str, zipfile.ZipInfo]]:
    """``[(path inside the version, member)]`` for one version: the page, or the folder minus its type's files."""
    single = members.get(f"versions/{vid}.html")
    if single is not None:
        return [(f"{vid}.html", single)]
    prefix = f"versions/{vid}/"
    out = []
    for rel, info in sorted(members.items()):
        if not rel.startswith(prefix):
            continue
        inner = rel[len(prefix):]
        if inner.split("/", 1)[0] == "artifact-type":
            continue        # the type's runtime, styles and reference guide: not this artifact's words
        out.append((inner, info))
    return out


def _text_of(zf: zipfile.ZipFile, files: list[tuple[str, zipfile.ZipInfo]]) -> tuple[str, int]:
    """The version's words and how many files were too large to read. Its own text files when it has any (a typed
    artifact's ``<name>.md`` beside the page drawn from it), else its pages' visible text."""
    texts = [(p, i) for p, i in files if p.lower().endswith(_TEXT_SUFFIXES)]
    chosen = texts or [(p, i) for p, i in files if p.lower().endswith(_PAGE_SUFFIXES)]
    parts: list[str] = []
    too_big = 0
    for path, info in chosen:
        raw = _read(zf, info)
        if raw is None:
            too_big += 1
            continue
        text = raw.decode("utf-8", errors="replace").strip() if texts else _page_text(raw)
        if not text:
            continue
        parts.append(f"## {PurePosixPath(path).name}\n\n{text}" if len(chosen) > 1 else text)
    return "\n\n".join(parts).strip(), too_big


def _clip(text: str, cap: int = TITLE_CAP) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= cap else text[: cap - 1].rstrip() + "…"


def _iso(stamp: str) -> bool:
    try:
        datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    return bool(stamp)


def _active(meta: dict) -> dict | None:
    versions = [v for v in meta.get("versions") or [] if isinstance(v, dict) and v.get("id")]
    if not versions:
        return None
    active = meta.get("active_version")
    return next((v for v in versions if v["id"] == active), None) or max(
        versions, key=lambda v: str(v.get("created_at") or ""))


def _episodes(aid: str, meta: dict, version: dict, text: str) -> list[dict]:
    title = _clip(version.get("title")) or "Untitled artifact"
    description = " ".join(str(version.get("description") or "").split())
    head = f"# {title}" + (f"\n\n{description}" if description else "")
    when = str(version.get("created_at") or meta.get("updated_at") or "").strip()
    extra = {"evidence_kind": "assistant",
             "claude_artifact": {"id": aid, "version": str(version["id"]),
                                 "versions": len(meta.get("versions") or [])}}

    def one(source_id: str, ep_title: str, body: str) -> dict:
        ep = {"title": ep_title, "source_id": source_id, "source": SOURCE, "origin": "claude-export",
              "body": body, "writer": "import", "extra": dict(extra),
              "source_updated_at": str(meta.get("updated_at") or version.get("created_at") or "") or None}
        if _iso(when):
            ep["timestamp"] = when
            ep["original_date"] = episode_ids.id_day(when)
        return ep

    sid = SOURCE_PREFIX + aid
    sections = folder_source.split_sections(text) if len(text) > folder_source.SPLIT_CHARS else []
    if len(sections) < 2:       # short, or long with no H2 to split on: one episode under the artifact's own id
        return [one(sid, title, f"{head}\n\n{text}".strip())]
    return [one(f"{sid}#{slug}", f"{title} › {heading}" if heading else title, f"{head}\n\n{section.strip()}".strip())
            for slug, heading, section in sections]


def parse(zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> ParsedArtifacts:
    """Every artifact among ``infos`` (the zip's ``artifacts/…`` members) as document episodes."""
    by_id: dict[str, dict[str, zipfile.ZipInfo]] = {}
    for info in infos:
        parts = PurePosixPath(info.filename).parts
        if is_artifact_member(parts) and not info.is_dir():
            by_id.setdefault(parts[1], {})["/".join(parts[2:])] = info
    out = ParsedArtifacts(artifacts=len(by_id))
    too_big = cut = 0
    for aid, members in sorted(by_id.items()):
        meta_info = members.get("artifact.json")
        try:
            meta = json.loads(zf.read(meta_info)) if meta_info is not None else {}
        except (ValueError, UnicodeDecodeError):
            meta = {}
        version = _active(meta) if isinstance(meta, dict) else None
        if version is None:
            out.empty += 1
            continue
        text, big = _text_of(zf, _version_files(members, str(version["id"])))
        too_big += big
        if not text:
            out.empty += 1
            continue
        if len(text) > MAX_ARTIFACT_CHARS:
            text = text[:MAX_ARTIFACT_CHARS].rstrip() + "\n\n[truncated]"
            cut += 1
        out.episodes += _episodes(aid, meta, version, text)
    if out.empty:
        out.warnings.append(f"{out.empty} Claude artifact{'' if out.empty == 1 else 's'} had no words to read "
                            "(a page of code only).")
    if too_big:
        out.warnings.append(f"{too_big} artifact file{'' if too_big == 1 else 's'} over 4 MB "
                            f"{'was' if too_big == 1 else 'were'} left out.")
    if cut:
        out.warnings.append(f"{cut} long artifact{'' if cut == 1 else 's'} {'was' if cut == 1 else 'were'} cut short.")
    return out
