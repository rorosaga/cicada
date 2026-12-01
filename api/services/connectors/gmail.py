"""Gmail — the mail worth remembering, read through the person's own Google sign-in (G155).

Built on ``tier2`` (the normal capture path: ``episode_staging``, scrub, one writer, no model at capture) and
``google_auth`` (the sign-in on the person's own OAuth client, read-only scopes only). **Nothing is ever written to
Gmail**: every request is a ``GET`` on a short list of read paths (:data:`_READ_PATHS`; anything else is refused before a
byte is sent), under the ``gmail.readonly`` scope.

**One episode per thread**, keyed ``gmail:<threadId>``, holding only the messages worth keeping. Which messages those
are is ``mail_importance.decide``'s rule (his own mail, the threads he answered, and received mail that is addressed to
him, is no list or robot, and shows a sign it matters), run on each message's *headers and labels alone*. A body is
fetched (``format=full``) only for a thread with a kept message, and only the kept messages' words are stored. What is
left out is counted by reason on the Sources row (a number and a word, never a subject, an address or a line of mail).

**Whose words.** A message from one of his addresses (the account plus its send-as aliases) is a ``user:`` turn, as his
sent iMessages are, unless its text carries a mark an agent leaves (:data:`_AGENT_MARK`): that one is ``assistant:``
(an agent sent it through his account). Every other sender is ``speaker:<label>`` from their display name: never a
``user:`` turn, whatever the thread says. Quoted replies are cut, so a line is stored once, under whoever wrote it.

**What was read, and from where.** First run: the last :data:`WINDOW_DAYS` days, listed once into a queue of thread ids
that each sync drains up to :data:`MAX_THREADS_PER_SYNC` (the cursor holds the queue, ids only). After that: incremental
through ``users.history.list`` from the stored ``historyId``; when Google has dropped that history (HTTP 404) the sync
reads a date window from its last success instead. Before the first window, the most recent :data:`LEARN_MESSAGES`
sent messages teach who he writes to.

**Correspondents are a hash.** "Someone he has written to" is kept as salted hashes in
``$CICADA_HOME/connectors/gmail-api-correspondents.json`` (0600, outside every bank and git, swept by Disconnect); the
address itself is never stored and the comparison is by hash.

Limits, said in ``network.md``: a thread deleted in Gmail is kept as it was; a thread that changes only in what it
skipped changes nothing here; mail older than the window is not read.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import html as htmllib
import json
import os
import re
import secrets as pysecrets
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses
from html.parser import HTMLParser
from pathlib import Path

from api.services import episode_ids, episode_staging, evidence, mail_importance
from api.services.connectors import base, google_auth, linear, tier2
from api.services.id_utils import sanitize_id

CHANNEL_ID = "gmail-api"
LABEL = "Gmail"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "thread"
TIER = tier2.TIER
ORIGIN = "gmail-api"
SOURCE_PREFIX = "gmail:"
SCRUB_WRITER = "gmail"
TOKEN_ENV = google_auth.TOKEN_ENV
#: No field: Gmail connects by a downloaded file and a sign-in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = google_auth.SECRET_NAMES
API_BASE = "https://gmail.googleapis.com"
TOKEN_HELP = None
READS = "Read-only. Signs in as you: the mail you sent, the threads you answered, and received mail that looks important."
REFUSED_WORDS = "Google signed Cicada out. Connect Gmail again in Sources → Gmail."
#: A sync that finishes the sign-in reads at once; the person is looking at the row.
SYNC_AFTER_CONNECT = True
CALLBACK_PATH = f"/sources/connectors/{CHANNEL_ID}/callback"

WINDOW_DAYS = 30
LEARN_MESSAGES = 300
LIST_PAGE = 500
MAX_LIST_PAGES = 6
MAX_HISTORY_PAGES = 10
MAX_THREADS_PER_SYNC = 60
LEARN_CONCURRENCY = 5
MAX_PENDING = 3000
MAX_ATTEMPTS = 3
MAX_TURNS = 60
TURN_CAP = 12000
TITLE_CAP = 200
LABEL_CAP = 64
MAX_CORRESPONDENTS = 50_000
MAX_BODY_BYTES = 400_000

METADATA_HEADERS = ["From", "To", "Cc", "Bcc", "Subject", "Date", "Message-ID", "List-Id", "List-Unsubscribe",
                    "List-Post", "Precedence", "Auto-Submitted"]
_HEX_ID = r"[0-9a-fA-F]{1,40}"
#: Every path this connector may ever ask for: reads only, never a path with an id it did not take from Gmail.
_READ_PATHS = re.compile(
    rf"^/gmail/v1/users/me/(?:profile|settings/sendAs|history|messages|threads|messages/{_HEX_ID}|threads/{_HEX_ID})$")
_RATE_REASONS = frozenset({"ratelimitexceeded", "userratelimitexceeded", "dailylimitexceeded", "quotaexceeded"})

_AGENT_MARK = linear._AGENT_MARK

#: The reasons a message is left out, in the person's words, for the Sources row (several enums share a phrase).
_SKIP_WORDS = {
    mail_importance.SKIP_BULK: "newsletters and notifications", mail_importance.SKIP_LIST: "newsletters and notifications",
    mail_importance.SKIP_ROBOT: "automatic senders", mail_importance.SKIP_NOT_TO_HIM: "not addressed to you",
    mail_importance.SKIP_NO_SIGNAL: "with no sign they matter", "draft": "unsent drafts"}


class WriteRefused(base.ConnectorError):
    """A request outside the read list was asked for; nothing was sent."""


def _self():
    return sys.modules[__name__]


def app_available() -> bool:
    return True


def how() -> str | None:
    return google_auth.how()


def needs_reconnect() -> bool:
    return google_auth.needs_reconnect()


def needs_client() -> bool:
    """The downloaded file is not chosen yet (the app's first two steps)."""
    return not google_auth.has_client()


def setup_url() -> str:
    return google_auth.SETUP_URL


def save_client(raw: bytes) -> None:
    google_auth.save_client(raw)


def authorize_url(state: str, *, base_url: str = "http://127.0.0.1:8000") -> str:
    return google_auth.authorize_url(state, base_url=base_url, callback_path=CALLBACK_PATH)


async def exchange_code(code: str, *, state: str = "", http_fn=None, base_url: str = "") -> None:
    await google_auth.exchange_code(code, state=state)


async def prepare() -> None:
    await google_auth.prepare()


async def revoke() -> None:
    await google_auth.revoke()


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not google_auth.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


def is_rate_limit_body(body) -> bool:
    """A 403 Google answers with a quota reason is a limit, not a refused account (``tier2._answer``'s hook)."""
    try:
        errors = (body or {}).get("error", {}).get("errors") or []
        return any(str(e.get("reason") or "").lower() in _RATE_REASONS for e in errors if isinstance(e, dict))
    except AttributeError:
        return False


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("Gmail connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


# --- who he writes to: salted hashes, outside the bank --------------------------------------------------------------


def known_addresses() -> frozenset[str]:
    """The addresses of people Cicada already knows (a Contacts card, a people page's email): ``mail_importance``'s
    ``known``. Empty for now — the hook is here so a reader of the bank's people can fill it without touching the rule."""
    return frozenset()


class Correspondents:
    """Addresses he has written to, held only as salted hashes. ``in`` compares by hash; the address is never kept."""

    def __init__(self, path: Path, account: str):
        self._path = path
        self.salt = ""
        self.hashes: set[str] = set()
        #: His sent mail has been read for correspondents once for this account (a window that kept nothing leaves
        #: no episode, so the sync cursor alone could not say so).
        self.learned = False
        self.dirty = False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict) and isinstance(data.get("salt"), str) and data["salt"]:
            self.salt = data["salt"]
            if data.get("account") == self._h(account) and isinstance(data.get("hashes"), list):
                self.hashes = {h for h in data["hashes"] if isinstance(h, str)}
                self.learned = data.get("learned") is True
        if not self.salt:
            self.salt = pysecrets.token_hex(16)
            self.dirty = True
        self.account = self._h(account)

    def _h(self, address: str) -> str:
        return hashlib.sha256(f"{self.salt}:{str(address).strip().lower()}".encode()).hexdigest()[:20]

    def add(self, address: str) -> None:
        h = self._h(address)
        if address and h not in self.hashes and len(self.hashes) < MAX_CORRESPONDENTS:
            self.hashes.add(h)
            self.dirty = True

    def __contains__(self, address) -> bool:
        return bool(address) and self._h(str(address)) in self.hashes

    def save(self) -> None:
        if not self.dirty:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".correspondents-", text=True)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"salt": self.salt, "account": self.account, "learned": self.learned,
                       "hashes": sorted(self.hashes)}, fh)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)
        self.dirty = False


def _correspondents_path() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / "connectors" / f"{CHANNEL_ID}-correspondents.json"


# --- the read-only API ---------------------------------------------------------------------------------------------


class Api:
    """Gmail's read endpoints, ``GET`` only, on :data:`_READ_PATHS` only."""

    def __init__(self, client: tier2.Client):
        self.client = client

    async def get(self, path: str, **params) -> dict:
        if not _READ_PATHS.match(path):
            raise WriteRefused("a Gmail request outside the read list was refused")
        data = await self.client.get(path, **params)
        return data if isinstance(data, dict) else {}


def _ms(message: dict) -> int:
    try:
        return int(message.get("internalDate") or 0)
    except (TypeError, ValueError):
        return 0


def _status_of(exc: Exception) -> int:
    return int(getattr(exc, "status", 0) or 0)


# --- reading a message -------------------------------------------------------------------------------------------


def _headers(message: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for h in ((message.get("payload") or {}).get("headers") or []):
        if isinstance(h, dict) and h.get("name"):
            out.setdefault(str(h["name"]).lower(), str(h.get("value") or ""))
    return out


def _decode_words(value: str) -> str:
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:  # noqa: BLE001 — a malformed encoded word is just text
        return value or ""


def _when(message: dict) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(message.get("internalDate")) / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _clip(text, cap: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= cap else value[: cap - 1].rstrip() + "…"


def speaker_label(sender: str) -> str:
    """``speaker:<label>`` from the sender's display name; the address's own name part when there is none."""
    name, addr = next(iter(getaddresses([_decode_words(sender)])), ("", ""))
    for source in (name, addr.split("@", 1)[0]):
        slug = sanitize_id(source) if source and source.strip() else ""
        if slug and slug != "unnamed":
            return slug[:LABEL_CAP]
    return "gmail-sender"


class _Plain(HTMLParser):
    """HTML to text: block tags break lines, script and style are dropped."""

    _BREAKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def strip_html(text: str) -> str:
    parser = _Plain()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 — broken markup: fall back to dropping every tag
        return htmllib.unescape(re.sub(r"<[^>]*>", " ", text))
    return "".join(parser.parts)


_ATTRIBUTION = re.compile(r"(?i)^\s*(?:on|el|le|am)\s.{3,300}?(?:wrote|escribi[oó]|a [ée]crit|schrieb)\s*:?\s*$")
_ORIGINAL = re.compile(r"(?i)^\s*-{2,}\s*original message\s*-{2,}\s*$|^\s*_{10,}\s*$")


def strip_quoted(text: str) -> str:
    """The new words of a message: everything from a reply's attribution line ("On …, X wrote:", an Outlook header
    block, "-----Original Message-----") on is the earlier mail, already stored under its own author; lines quoted
    with ``>`` go too."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cut = len(lines)
    for i, line in enumerate(lines):
        joined = line + " " + lines[i + 1] if i + 1 < len(lines) else line
        if _ORIGINAL.match(line) or _ATTRIBUTION.match(line) or (_ATTRIBUTION.match(joined) and re.match(
                r"(?i)^\s*(?:on|el|le|am)\s", line) and not line.rstrip().endswith((".", "?", "!"))):
            cut = i
            break
        if re.match(r"(?i)^\s*(?:from|de|von)\s*:\s", line) and any(
                re.match(r"(?i)^\s*(?:sent|date|enviado|fecha|gesendet)\s*:", n) for n in lines[i + 1:i + 5]):
            cut = i
            break
    kept = [ln for ln in lines[:cut] if not ln.lstrip().startswith(">")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _charset(part: dict) -> str:
    for h in part.get("headers") or []:
        if isinstance(h, dict) and str(h.get("name") or "").lower() == "content-type":
            m = re.search(r"charset\s*=\s*\"?([\w.-]+)", str(h.get("value") or ""), re.I)
            if m:
                return m.group(1)
    return "utf-8"


def _decode_part(part: dict) -> str:
    data = (part.get("body") or {}).get("data")
    if not isinstance(data, str) or not data:
        return ""
    try:
        raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))[:MAX_BODY_BYTES]
    except (ValueError, TypeError):
        return ""
    try:
        return raw.decode(_charset(part), errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def body_text(payload: dict) -> str:
    """The words of a message's payload: its text/plain parts, else its HTML stripped; attachments never."""
    plain: list[str] = []
    page: list[str] = []

    def walk(part) -> None:
        if not isinstance(part, dict) or part.get("filename"):
            return
        if part.get("parts"):
            for child in part["parts"]:
                walk(child)
            return
        mime = str(part.get("mimeType") or "").lower()
        if mime == "text/plain":
            plain.append(_decode_part(part))
        elif mime == "text/html":
            page.append(_decode_part(part))

    walk(payload)
    text = "\n".join(p for p in plain if p.strip()) if any(p.strip() for p in plain) else strip_html("\n".join(page))
    return text.strip()


def attribute(sender: str, *, mine: set[str] | frozenset[str], text: str = "", sent: bool = True) -> tuple[str, str]:
    """(turn marker, why) for one kept message. Only a message he sent (Gmail's ``SENT`` label) from his own address is
    ever a ``user`` turn, and an agent's mark in its text demotes it to ``assistant``; everyone else, a forged ``From:``
    of his address included, is ``speaker:<label>``."""
    addr = mail_importance.address(sender)
    if sent and addr and addr in mine:
        return ("assistant", "agent-mark") if _AGENT_MARK.search(text or "") else ("user", "own")
    return f"speaker:{speaker_label(sender)}", "other"


def _subject(messages: list[dict]) -> str:
    for m in messages:
        subject = _decode_words(_headers(m).get("subject", ""))
        subject = re.sub(r"(?i)^\s*(?:(?:re|fwd?|rv|aw)\s*:\s*)+", "", " ".join(subject.split()))
        if subject:
            return _clip(subject, TITLE_CAP)
    return "Email"


def draft_for(thread_id: str, kept: list[dict], subject_from: list[dict], mine) -> episode_staging.EpisodeDraft | None:
    """One thread's kept messages (``format=full``, oldest first) as an episode, or None when none has words."""
    turns: list[episode_staging.Turn] = []
    for m in kept[:MAX_TURNS]:
        headers = _headers(m)
        text = strip_quoted(body_text(m.get("payload") or {}))
        if not text:
            continue
        sent = "SENT" in {str(x).upper() for x in m.get("labelIds") or []}
        marker, _why = attribute(headers.get("from", ""), mine=mine, text=text, sent=sent)
        when = _when(m)
        turns.append(episode_staging.Turn(text=evidence.quote_markers(_clip(text, TURN_CAP)), speaker=marker,
                                          ts=when.isoformat() if when else None))
    first = _when(kept[0]) if kept else None
    last = _when(kept[-1]) if kept else None
    if not turns or not re.fullmatch(_HEX_ID, thread_id or ""):
        return None
    draft = episode_staging.EpisodeDraft(
        title=_subject(subject_from), source_id=SOURCE_PREFIX + thread_id,
        source_updated_at=last.isoformat() if last else None,
        timestamp=episode_staging.normalise_timestamp(first.isoformat()) if first else None,
        original_date=episode_ids.id_day(first) if first else None,
        source=ORIGIN, origin=ORIGIN, turns=turns, writer=SCRUB_WRITER,
        extra={"source": ORIGIN, "gmail_thread": thread_id})
    draft.redate = False
    return draft


# --- deciding which messages of a thread are read ---------------------------------------------------------------------


def judge(messages: list[dict], mine, correspondents, known) -> tuple[list[dict], Counter]:
    """(the messages to keep, counts of why the others were left out) for one thread's metadata. His own unsent
    drafts are never mail. ``thread_has_his_reply`` is any message carrying SENT."""
    live = [m for m in messages if "DRAFT" not in {str(x).upper() for x in m.get("labelIds") or []}]
    his_reply = any("SENT" in {str(x).upper() for x in m.get("labelIds") or []} for m in live)
    skipped: Counter = Counter({"draft": len(messages) - len(live)}) if len(messages) != len(live) else Counter()
    kept: list[dict] = []
    for m in live:
        headers = _headers(m)
        msg = mail_importance.Message(
            sender=_decode_words(headers.get("from", "")), to=[headers.get("to", "")], cc=[headers.get("cc", "")],
            labels=frozenset(str(x) for x in m.get("labelIds") or []), headers=headers, thread_has_his_reply=his_reply,
            sent="SENT" in {str(x).upper() for x in m.get("labelIds") or []})
        keep, why = mail_importance.decide(msg, mine=mine, correspondents=correspondents, known=known)
        if keep:
            kept.append(m)
        else:
            skipped[why] += 1
    return kept, skipped


def learn_from(messages: list[dict], mine, correspondents: Correspondents) -> None:
    """Every address he wrote to, from his own sent messages (never a draft), as a hash."""
    for m in messages:
        labels = {str(x).upper() for x in m.get("labelIds") or []}
        h = _headers(m)
        if "DRAFT" in labels or "SENT" not in labels:
            continue
        for addr in mail_importance.addresses([h.get("to", ""), h.get("cc", ""), h.get("bcc", "")]):
            if addr not in mine:
                correspondents.add(addr)


# --- one sync ------------------------------------------------------------------------------------------------------


def _meta_params() -> dict:
    return {"format": "metadata", "metadataHeaders": METADATA_HEADERS}


async def _send_as(api: Api, email: str) -> set[str]:
    mine = {email}
    try:
        data = await api.get("/gmail/v1/users/me/settings/sendAs")
    except tier2.Refused:
        raise
    except base.ConnectorError:
        return mine         # aliases are a refinement: the account's own address alone still works
    for row in data.get("sendAs") or []:
        addr = mail_importance.address((row or {}).get("sendAsEmail")) if isinstance(row, dict) else ""
        if addr:
            mine.add(addr)
    return mine


async def _learn(api: Api, mine: set[str], correspondents: Correspondents) -> None:
    """The most recent sent messages, once: who he writes to, before the window decides anything by it."""
    seen = 0
    token = None
    while seen < LEARN_MESSAGES:
        data = await api.get("/gmail/v1/users/me/messages", q="in:sent", maxResults=min(100, LEARN_MESSAGES - seen),
                             pageToken=token)
        ids = [m.get("id") for m in data.get("messages") or [] if isinstance(m, dict) and m.get("id")]
        for start in range(0, len(ids), LEARN_CONCURRENCY):
            got = await asyncio.gather(
                *(api.get(f"/gmail/v1/users/me/messages/{mid}", **_meta_params()) for mid in ids[start:start + LEARN_CONCURRENCY]),
                return_exceptions=True)
            for one in got:
                if isinstance(one, tier2.Refused):
                    raise one
                if isinstance(one, dict):       # any other failure is one message not learned from, nothing more
                    learn_from([one], mine, correspondents)
        seen += len(ids)
        token = data.get("nextPageToken")
        if not token or not ids:
            break


async def _list_window(api: Api, since: int) -> list[str]:
    out: list[str] = []
    token = None
    for _ in range(MAX_LIST_PAGES):
        data = await api.get("/gmail/v1/users/me/threads", q=f"after:{since}", maxResults=LIST_PAGE, pageToken=token)
        out.extend(str(t["id"]) for t in data.get("threads") or [] if isinstance(t, dict) and t.get("id"))
        token = data.get("nextPageToken")
        if not token:
            break
    return out


async def _list_history(api: Api, start: str) -> tuple[list[str], str | None]:
    """(thread ids that changed since ``start``, the newest historyId) — ids in the order Gmail lists them."""
    out: list[str] = []
    token = None
    newest = None
    for _ in range(MAX_HISTORY_PAGES):
        data = await api.get("/gmail/v1/users/me/history", startHistoryId=start,
                             historyTypes=["messageAdded", "labelAdded"], maxResults=500, pageToken=token)
        newest = str(data.get("historyId") or newest or "") or newest
        for entry in data.get("history") or []:
            if not isinstance(entry, dict):
                continue
            for key in ("messagesAdded", "labelsAdded"):
                for item in entry.get(key) or []:
                    tid = ((item or {}).get("message") or {}).get("threadId") if isinstance(item, dict) else None
                    if tid:
                        out.append(str(tid))
        token = data.get("nextPageToken")
        if not token:
            break
    return out, newest


def _dedupe(ids) -> list[str]:
    seen: set[str] = set()
    return [i for i in ids if i and not (i in seen or seen.add(i))]


def _words(read: int, skipped: Counter, unreadable: int, waiting: int, listed_first: bool) -> str | None:
    parts: list[str] = []
    if waiting:
        parts.append(f"Reading your Gmail: {read} thread(s) this time; the next sync carries on.")
    elif read:
        parts.append(f"Read {read} thread(s).")
    elif listed_first:
        parts.append("Gmail listed no mail worth remembering in the last month.")
    grouped: Counter = Counter()
    for why, n in skipped.items():
        grouped[_SKIP_WORDS.get(why, "other")] += n
    if grouped:
        parts.append("Left out " + ", ".join(f"{n} {w}" for w, n in grouped.most_common()) + ".")
    if unreadable:
        parts.append(f"{unreadable} thread(s) could not be read; the next sync tries again.")
    return " ".join(parts) or None


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    api = Api(client)
    profile = await api.get("/gmail/v1/users/me/profile")
    email = mail_importance.address(profile.get("emailAddress")) or google_auth.account_email()
    if not email:
        raise tier2.Refused(REFUSED_WORDS, kind="sign-in")
    mine = await _send_as(api, email)
    correspondents = Correspondents(_correspondents_path(), email)
    cursor = dict(cursor or {})
    if cursor.get("account") != correspondents.account:
        cursor = {}                                 # another account than the one this position was made with
    now = int(time.time())
    first_run = not cursor.get("history_id")
    if not correspondents.learned:
        await _learn(api, mine, correspondents)
        correspondents.learned, correspondents.dirty = True, True
        correspondents.save()
    pending = [str(x) for x in cursor.get("pending") or []]
    history_id = str(cursor.get("history_id") or "")
    if first_run:
        history_id = str(profile.get("historyId") or "")
        pending = _dedupe([*pending, *await _list_window(api, now - WINDOW_DAYS * 86400)])
    else:
        try:
            changed, newest = await _list_history(api, history_id)
        except tier2.Refused:
            raise
        except base.ConnectorError as exc:
            if _status_of(exc) != 404:
                raise
            # Google no longer holds that history: read a date window from the last success instead.
            since = max(int(cursor.get("synced_at") or 0) - 86400, now - WINDOW_DAYS * 86400)
            changed, newest = await _list_window(api, since), str(profile.get("historyId") or "")
        pending = _dedupe([*pending, *changed])
        history_id = newest or history_id
    pending = pending[:MAX_PENDING]

    known = known_addresses()
    attempts = {str(k): int(v) for k, v in (cursor.get("attempts") or {}).items() if str(k) in pending}
    batch = tier2.Batch()
    skipped: Counter = Counter()
    unreadable = 0
    done = 0
    again: list[str] = []
    while pending and done < MAX_THREADS_PER_SYNC:
        tid = pending.pop(0)
        done += 1
        try:
            if not re.fullmatch(_HEX_ID, tid):
                continue
            meta = await api.get(f"/gmail/v1/users/me/threads/{tid}", **_meta_params())
            messages = sorted((m for m in meta.get("messages") or [] if isinstance(m, dict)),
                              key=_ms)
            learn_from(messages, mine, correspondents)
            kept, counts = judge(messages, mine, correspondents, known)
            skipped.update(counts)
            if not kept:
                continue
            full = await api.get(f"/gmail/v1/users/me/threads/{tid}", format="full")
            by_id = {m.get("id"): m for m in full.get("messages") or [] if isinstance(m, dict)}
            keep_ids = [m.get("id") for m in kept]
            draft = draft_for(tid, [by_id[i] for i in keep_ids if i in by_id], messages, mine)
        except tier2.Refused:
            raise
        except base.ConnectorError as exc:
            if _status_of(exc) == 404:
                continue                            # the thread is gone: nothing to read
            attempts[tid] = attempts.get(tid, 0) + 1
            if attempts[tid] < MAX_ATTEMPTS:
                again.append(tid)
            unreadable += 1
            continue
        if draft is not None:
            batch.drafts.append(draft)
            batch.seen += 1
    correspondents.save()
    pending = [*pending, *again]
    batch.cursor = {"account": correspondents.account, "history_id": history_id, "pending": pending, "synced_at": now, "attempts": {k: v for k, v in attempts.items() if k in pending}}
    batch.words = _words(batch.seen, skipped, unreadable, len(pending), first_run)
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "attribute", "draft_for", "fetch", "judge", "strip_quoted", "sync"]
