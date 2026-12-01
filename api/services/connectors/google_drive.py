"""Google Docs, through Drive — the documents the person owns or edited lately, read through their Google sign-in (G155).

Built on ``tier2`` and ``google_auth`` like Gmail and Calendar: one more consent on the one Google sign-in (the row's
service is ``drive``; the scope ``drive.readonly``), no second client file. **Nothing is ever written to Google**: every
request is a ``GET`` on :data:`_READ_PATHS`, and none of them ever carries ``alt=media`` (a file's bytes are never
downloaded; a Google Doc is *exported* as text).

**Docs only** (``application/vnd.google-apps.document``): no Sheets, Slides, PDFs, images or any other file. A document is
read when it is the person's (``ownedByMe``) or one they edited (``modifiedByMeTime``) and it changed within the last
:data:`DAYS_RECENT` days: a narrow, bounded set. One episode per document, keyed ``google-drive:<fileId>``, its text
exported once as ``text/plain`` and **rewritten in place** when the document changes (the stager's hash decides; a
revision is read as a revision of itself). The document's ``webViewLink`` rides the episode, the citable source.

**Whose words — never ``user:``, never in the person's favour on a guess.** A document has several editors and agents
write documents through the account too (Docs is one of the places an agent works for the person), and the export is one
blob with no per-line author. So the rule is Linear's and ClickUp's, applied to the document as a whole:

* ``assistant`` when the document's last editor is the signed-in account (``lastModifyingUser.me``): the text is kept as
  written under their account, not provably their typing — and when it carries a mark agents leave
  (:data:`linear._AGENT_MARK`) whoever it is attributed to;
* ``speaker:<label>`` when someone else made the last change (the document as it now stands is theirs);
* ``assistant`` when the editor cannot be read at all.

A claim on an ``assistant`` line is ``external:google-drive``. Quoted markers inside the text (``User:``) are neutralised,
so a pasted transcript never opens a turn of the person's.

**What is read, and when.** The first sync lists the person's recent documents once (``files.list``, newest first) and
takes Google's own ``changes`` start token first, so nothing between is missed; after that only ``changes.list`` from the
stored token, which also says what was trashed or removed (those episodes are tombstoned, kept, never deleted). Ids wait
in a queue that each sync drains up to :data:`MAX_DOCS_PER_SYNC` (a large first window is read over several syncs); the
cursor holds ids and Google's token only, outside the bank. A document's text is cut at :data:`DOC_CAP` characters.
"""

from __future__ import annotations

import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import episode_ids, episode_staging, evidence
from api.services.connectors import base, google_auth, linear, tier2
from api.services.id_utils import sanitize_id

CHANNEL_ID = "google-drive"
LABEL = "Google Docs"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "document"
TIER = tier2.TIER
ORIGIN = "google-drive"
SOURCE_PREFIX = "google-drive:"
SCRUB_WRITER = "google-drive"
SERVICE = "drive"
TOKEN_ENV = google_auth.TOKEN_ENV
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = google_auth.SECRET_NAMES
API_BASE = "https://www.googleapis.com"
TOKEN_HELP = None
READS = "Read-only. Signs in as you: the Google Docs you own or edited in the last 90 days, as text. No other file type."
REFUSED_WORDS = "Google signed Cicada out. Connect Google Docs again in Sources → Google Docs."
SYNC_AFTER_CONNECT = True
CALLBACK_PATH = f"/sources/connectors/{CHANNEL_ID}/callback"

DOC_MIME = "application/vnd.google-apps.document"
DAYS_RECENT = 90
LIST_PAGE = 100
MAX_LIST_PAGES = 3
MAX_CHANGE_PAGES = 5
MAX_DOCS_PER_SYNC = 40
MAX_PENDING = 600
MAX_ATTEMPTS = 3
DOC_CAP = 40_000
TITLE_CAP = 200
LABEL_CAP = 64
MAX_EXPORT_CHARS = 400_000

_ID = r"[A-Za-z0-9_-]{6,128}"
#: Every path this connector may ask for. ``alt=media`` (a file's bytes) is refused wherever it appears.
_READ_PATHS = re.compile(rf"^/drive/v3/(?:files|changes|changes/startPageToken|files/{_ID}|files/{_ID}/export)$")
_FILE_FIELDS = ("id,name,mimeType,trashed,webViewLink,createdTime,modifiedTime,modifiedByMeTime,ownedByMe,"
                "owners(displayName,me),lastModifyingUser(displayName,me)")


class WriteRefused(base.ConnectorError):
    """A request outside the read list (or one asking for a file's bytes) was asked for; nothing was sent."""


def _self():
    return sys.modules[__name__]


def app_available() -> bool:
    return True


def how() -> str | None:
    return google_auth.how() if google_auth.has_service(SERVICE) else None


def needs_reconnect() -> bool:
    return google_auth.has_service(SERVICE) and google_auth.needs_reconnect()


def needs_client() -> bool:
    return not google_auth.has_client()


def setup_url() -> str:
    return google_auth.SETUP_URL


def save_client(raw: bytes) -> None:
    google_auth.save_client(raw)


def authorize_url(state: str, *, base_url: str = "http://127.0.0.1:8000") -> str:
    return google_auth.authorize_url(state, base_url=base_url, callback_path=CALLBACK_PATH, service=SERVICE)


async def exchange_code(code: str, *, state: str = "", http_fn=None, base_url: str = "") -> None:
    await google_auth.exchange_code(code, state=state)


async def prepare() -> None:
    await google_auth.prepare()


async def revoke() -> None:
    await google_auth.revoke(SERVICE)


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def is_connected() -> bool:
    return google_auth.has_service(SERVICE) and not google_auth.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    google_auth.forget_service(_self(), SERVICE)


is_rate_limit_body = google_auth.is_rate_limit_body


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Google Docs connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- the transport: JSON, and the exported text of a document ---------------------------------------------------------


async def transport(method: str, url: str, *, headers: dict, params: dict | None = None, json: dict | None = None):
    """The live transport (tests replace it): Google's host only, no redirect, no cookie. A JSON answer is parsed; a
    ``text/plain`` answer (a document's export) is returned as text, cut at :data:`MAX_EXPORT_CHARS`."""
    import httpx

    async with httpx.AsyncClient(follow_redirects=False, timeout=tier2.TIMEOUT_SECONDS) as client:
        resp = await client.request(method, url, headers=headers, params=params, json=json)
    ctype = resp.headers.get("content-type", "")
    body = None
    if resp.content:
        if "json" in ctype:
            try:
                body = resp.json()
            except ValueError:
                body = None
        elif ctype.startswith("text/"):
            body = resp.text[:MAX_EXPORT_CHARS]
    return tier2.Response(resp.status_code, body, {k.lower(): v for k, v in resp.headers.items()})


TRANSPORT = transport


# --- the read-only API ---------------------------------------------------------------------------------------------


class Api:
    """Drive's read endpoints, ``GET`` only, on :data:`_READ_PATHS` only, never asking for a file's bytes."""

    def __init__(self, client: tier2.Client):
        self.client = client

    async def get(self, path: str, **params):
        if not _READ_PATHS.match(path) or "alt" in params:
            raise WriteRefused("a Google Docs request outside the read list was refused")
        return await self.client.get(path, **params)


def _status_of(exc: Exception) -> int:
    return int(getattr(exc, "status", 0) or 0)


# --- one document --------------------------------------------------------------------------------------------------


def _when(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _clip(text, cap: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= cap else value[: cap - 1].rstrip() + "…"


def label_of(name) -> str:
    slug = sanitize_id(str(name or "")) if str(name or "").strip() else ""
    return slug[:LABEL_CAP] if slug and slug != "unnamed" else "google-docs-user"


def attribute(meta: dict, text: str = "") -> tuple[str, str]:
    """(turn marker, why) for a document's text. Never ``user``: nothing the export or Drive's metadata says proves a
    person, rather than an agent signed in as them, typed it."""
    last = meta.get("lastModifyingUser") if isinstance(meta.get("lastModifyingUser"), dict) else {}
    if linear._AGENT_MARK.search(text or ""):
        return "assistant", "agent-mark"
    if last.get("me"):
        return "assistant", "account"
    if last.get("displayName"):
        return f"speaker:{label_of(last['displayName'])}", "other"
    return "assistant", "unknown"


def wanted(meta: dict, now: datetime) -> bool:
    """A document the person owns or edited, changed lately, not in the trash."""
    if meta.get("mimeType") != DOC_MIME or meta.get("trashed"):
        return False
    cutoff = now - timedelta(days=DAYS_RECENT)
    changed = _when(meta.get("modifiedTime"))
    mine_edit = _when(meta.get("modifiedByMeTime"))
    if mine_edit is not None and mine_edit >= cutoff:
        return True
    return bool(meta.get("ownedByMe")) and changed is not None and changed >= cutoff


def source_id(file_id: str) -> str:
    return SOURCE_PREFIX + file_id


def draft_for(meta: dict, text: str) -> episode_staging.EpisodeDraft | None:
    fid = str(meta.get("id") or "")
    body = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not re.fullmatch(_ID, fid) or not body:
        return None
    marker, _why = attribute(meta, body)
    shown = _clip(body, DOC_CAP) + ("\n\n[Cut here: the document is longer.]" if len(body) > DOC_CAP else "")
    modified = _when(meta.get("modifiedTime"))
    turn = episode_staging.Turn(text=evidence.quote_markers(shown), speaker=marker,
                                ts=modified.isoformat() if modified else None)
    extra = {"source": ORIGIN, "drive_file_id": fid}
    if str(meta.get("webViewLink") or "").startswith("https://"):
        extra["doc_link"] = str(meta["webViewLink"])
    draft = episode_staging.EpisodeDraft(
        title=_clip(" ".join(str(meta.get("name") or "Untitled document").split()), TITLE_CAP),
        source_id=source_id(fid), source_updated_at=modified.isoformat() if modified else None,
        timestamp=episode_staging.normalise_timestamp(modified.isoformat()) if modified else None,
        original_date=episode_ids.id_day(modified) if modified else None,
        source=ORIGIN, origin=ORIGIN, turns=[turn], writer=SCRUB_WRITER, extra=extra)
    draft.redate = False
    return draft


# --- one sync --------------------------------------------------------------------------------------------------------


def _dedupe(ids) -> list[str]:
    seen: set[str] = set()
    return [i for i in ids if i and not (i in seen or seen.add(i))]


async def _list_recent(api: Api, now: datetime) -> list[str]:
    """The ids of the documents changed within the window that the account owns or may edit, newest first."""
    since = (now - timedelta(days=DAYS_RECENT)).strftime("%Y-%m-%dT%H:%M:%S")
    query = (f"mimeType = '{DOC_MIME}' and trashed = false and modifiedTime > '{since}' "
             "and ('me' in owners or 'me' in writers)")
    out: list[str] = []
    token = None
    for _ in range(MAX_LIST_PAGES):
        data = await api.get("/drive/v3/files", q=query, orderBy="modifiedTime desc", pageSize=LIST_PAGE,
                             pageToken=token, fields="nextPageToken,files(id)")
        out.extend(str(f["id"]) for f in (data or {}).get("files") or [] if isinstance(f, dict) and f.get("id"))
        token = (data or {}).get("nextPageToken")
        if not token:
            break
    return out


async def _changes(api: Api, start: str) -> tuple[list[str], list[str], str]:
    """(ids that changed, ids trashed or removed, the token to keep) since ``start``."""
    changed: list[str] = []
    gone: list[str] = []
    token = start
    for _ in range(MAX_CHANGE_PAGES):
        data = await api.get("/drive/v3/changes", pageToken=token, pageSize=LIST_PAGE, includeRemoved="true",
                             fields="nextPageToken,newStartPageToken,changes(fileId,removed,file(id,mimeType,trashed))")
        for row in (data or {}).get("changes") or []:
            if not isinstance(row, dict) or not row.get("fileId"):
                continue
            file = row.get("file") if isinstance(row.get("file"), dict) else {}
            if row.get("removed") or file.get("trashed"):
                gone.append(str(row["fileId"]))
            elif not file or file.get("mimeType") == DOC_MIME:
                changed.append(str(row["fileId"]))
        if data and data.get("newStartPageToken"):
            return changed, gone, str(data["newStartPageToken"])
        token = (data or {}).get("nextPageToken")
        if not token:
            break
    return changed, gone, token or start


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    api = Api(client)
    email = google_auth.account_email()
    if not email:
        raise tier2.Refused(REFUSED_WORDS, kind="sign-in")
    import hashlib

    account = hashlib.sha256(f"drive:{email.lower()}".encode()).hexdigest()[:16]
    cursor = dict(cursor or {})
    if cursor.get("account") != account:
        cursor = {}
    now = datetime.now(timezone.utc)
    pending = [str(x) for x in cursor.get("pending") or []]
    page_token = str(cursor.get("page_token") or "")
    batch = tier2.Batch()
    gone: list[str] = []
    if not page_token:
        start = await api.get("/drive/v3/changes/startPageToken")
        page_token = str((start or {}).get("startPageToken") or "")
        pending = _dedupe([*pending, *await _list_recent(api, now)])
    else:
        changed, gone, page_token = await _changes(api, page_token)
        pending = _dedupe([*pending, *changed])
    pending = [p for p in pending if p not in set(gone)][:MAX_PENDING]
    attempts = {str(k): int(v) for k, v in (cursor.get("attempts") or {}).items() if str(k) in pending}
    deleted = {source_id(g) for g in gone if re.fullmatch(_ID, g)}
    again: list[str] = []
    read = skipped = unreadable = done = 0
    while pending and done < MAX_DOCS_PER_SYNC:
        fid = pending.pop(0)
        done += 1
        try:
            if not re.fullmatch(_ID, fid):
                continue
            meta = await api.get(f"/drive/v3/files/{fid}", fields=_FILE_FIELDS)
            meta = meta if isinstance(meta, dict) else {}
            if meta.get("trashed"):
                deleted.add(source_id(fid))
                continue
            if not wanted(meta, now):
                skipped += 1
                continue
            text = await api.get(f"/drive/v3/files/{fid}/export", mimeType="text/plain")
            draft = draft_for(meta, text if isinstance(text, str) else "")
        except tier2.Refused:
            raise
        except base.ConnectorError as exc:
            if _status_of(exc) == 404:
                deleted.add(source_id(fid))         # no longer there for this account
                continue
            attempts[fid] = attempts.get(fid, 0) + 1
            if attempts[fid] < MAX_ATTEMPTS:
                again.append(fid)
            unreadable += 1
            continue
        if draft is not None:
            batch.drafts.append(draft)
            read += 1
    pending = [*pending, *again]
    wanted_ids = {d.source_id for d in batch.drafts}
    batch.deleted = sorted(deleted - wanted_ids)
    batch.seen = read
    batch.cursor = {"account": account, "page_token": page_token, "pending": pending, "synced_at": int(time.time()),
                    "attempts": {k: v for k, v in attempts.items() if k in pending}}
    batch.words = _words(read, skipped, unreadable, len(pending))
    return batch


def _words(read: int, skipped: int, unreadable: int, waiting: int) -> str | None:
    parts: list[str] = []
    if waiting:
        parts.append(f"Reading your documents: {read} this time; the next sync carries on.")
    elif read:
        parts.append(f"Read {read} document(s).")
    if skipped:
        parts.append(f"Left out {skipped} not yours or not changed lately.")
    if unreadable:
        parts.append(f"{unreadable} document(s) could not be read; the next sync tries again.")
    return " ".join(parts) or None


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "attribute", "draft_for", "fetch", "sync", "wanted"]
