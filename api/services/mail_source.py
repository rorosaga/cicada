"""Apple Mail, read by the app and stored here as one episode per thread (G155).

**Who reads what.** The APP asks Mail's own AppleScript (``osascript``, the Automation prompt, only after the person
turned the reader on and ticked an account) and posts what it read; this module never opens a path and never reads
``~/Library/Mail`` (the Awake rail). Two posts per read, both through :func:`plan`:

* ``screen`` — headers only (sender, recipients, the thread ids, the few list headers, Mail's junk and flag marks). Every
  message goes through :func:`api.services.mail_importance.decide`; a message it rejects is never stored and the app
  never fetches its body. The answer names the messages to read, and those already stored.
* ``sync`` — the kept messages with their words. :func:`plan` decides again (a newer or buggier app cannot widen what is
  stored), strips each body, and stages one episode per thread.

**Whose words.** A message from one of the person's own addresses (an account's addresses, or whoever sent a message
found in a Sent mailbox) is a ``user:`` turn, unless it carries an agent's mark (``connectors.linear._AGENT_MARK``'s
idea), when it is ``assistant:``. Every other sender is ``speaker:<label>:``, the label from the sender's display name
(else the part of the address before ``@``). The label is one per address in a thread; two people sharing a display name
get ``-2``. Nobody else's words are ever a ``user:`` turn.

**Shape.** One episode per thread, source id ``apple-mail:<hash of the thread's root message id>``. A thread is every
message whose ``Message-ID`` / ``In-Reply-To`` / ``References`` ids meet, within the post and the thread ids a stored
episode already holds (``thread_refs``, hashes — never a raw id); the root is the first ``References`` id, else
``In-Reply-To``, else the message's own id, so a thread keeps its key when an older message arrives later. One body line
per message, line breaks folded to spaces so nothing in a message can open a turn; each line's time is the message's
received time (the ``turns`` sidecar). A new message in a stored thread rebuilds the episode from its own body and
re-stages it in place (``episode_staging``: the edit is a revision Sleep reads).

**What is kept at rest.** Message ids, addresses and ids are stored hashed (``message_keys``, ``thread_refs``,
``mail_participants``); the addresses the person has written to live in ``sources/mail.json`` as salted hashes, so the
importance filter's "he has written to them" survives the next read without an address on disk. Quoted replies, the
"On … wrote:" tail, an Outlook ``From:/Sent:`` block and a signature are cut before anything is kept; each turn is
capped; the stager scrubs. No model runs here.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from dataclasses import dataclass, field
from pathlib import Path

from api.services import episode_ids, episode_staging, evidence, mail_importance, markdown_parser, private_store
from api.services.episode_staging import EpisodeDraft, Turn
from api.services.id_utils import sanitize_id

CHANNEL_ID = "apple-mail"
ORIGIN = "apple-mail"
SOURCE = "apple-mail"
SCRUB_WRITER = "apple-mail"
LABEL = "Mail"
SOURCE_PREFIX = "apple-mail:"
SETTINGS_FILENAME = "mail.json"
MAX_MESSAGES_PER_REQUEST = 600
MAX_ACCOUNTS = 40
MAX_CORRESPONDENTS = 20_000
MAX_THREAD_REFS = 300
MAX_TURN_CHARS = 4000
#: Mailbox kinds the app names (it knows the mailbox's own name); anything else is ``other``.
KINDS = frozenset({"inbox", "sent", "other"})

#: What an agent leaves in text it writes (``connectors.linear._AGENT_MARK``): used only to demote a message to
#: ``assistant``, never to promote anything to the person.
_AGENT_MARK = re.compile(r"(?im)^\s*\+\+\+\s*agent notes\b|generated with \[?claude|co-authored-by:|claude-session:"
                         r"|^\s*🤖")
_LOCK = threading.RLock()


class PayloadError(ValueError):
    """A request the backend cannot trust — answered 422, nothing staged."""


# --- Settings: only the addresses the person has written to, salted and hashed --------------------------------------


def settings_path(memory_path: Path) -> Path:
    return Path(memory_path) / "sources" / SETTINGS_FILENAME


def _load(memory_path: Path) -> dict:
    try:
        data = json.loads(settings_path(memory_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    correspondents = [str(h) for h in data.get("correspondents") or [] if re.fullmatch(r"[0-9a-f]{20}", str(h))]
    return {"salt": str(data.get("salt") or ""), "correspondents": correspondents}


def _write(memory_path: Path, data: dict) -> None:
    path = settings_path(memory_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


class _Hashed:
    """A set of salted address hashes that answers ``addr in it`` for a bare address — all the importance filter asks of
    its ``correspondents`` and ``known`` sets, so no address is kept on disk."""

    def __init__(self, salt: str, hashes) -> None:
        self.salt = salt
        self.hashes = set(hashes)

    def key(self, addr: str) -> str:
        return hashlib.sha256(f"{self.salt}:{addr.strip().lower()}".encode()).hexdigest()[:20]

    def __contains__(self, addr) -> bool:
        return bool(addr) and self.key(str(addr)) in self.hashes


def _correspondents(memory_path: Path) -> tuple[_Hashed, bool]:
    data = _load(memory_path)
    created = not data["salt"]
    return _Hashed(data["salt"] or secrets.token_hex(8), data["correspondents"]), created


def _learn(memory_path: Path, known: _Hashed, created: bool, addrs: set[str], *, persist: bool) -> None:
    """Add the addresses the person wrote to, for this pass; written to the bank only when ``persist`` and something
    changed (a screen computes and stores nothing)."""
    new = {known.key(a) for a in addrs if a} - known.hashes
    if not new and not (created and persist):
        return
    merged = (list(known.hashes) + sorted(new))[-MAX_CORRESPONDENTS:]
    known.hashes = set(merged)
    if persist:
        _write(memory_path, {"salt": known.salt, "correspondents": merged})


# --- Parsing one posted message -------------------------------------------------------------------------------------


def _h(value: str, n: int = 20) -> str:
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:n]


def _mid(raw) -> str:
    """A message id as a hash, case-folded and without its angle brackets; "" when there is none."""
    text = str(raw or "").strip().strip("<>").strip().lower()
    return _h(text) if text else ""


def _ids(raw) -> list[str]:
    """Every message id of a ``References`` / ``In-Reply-To`` header, as hashes, in order."""
    found = re.findall(r"<([^<>\s]+)>", str(raw or "")) or str(raw or "").split()
    out: list[str] = []
    for item in found:
        mid = _mid(item)
        if mid and mid not in out:
            out.append(mid)
    return out


_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")


def _name_of(raw) -> str:
    """The display name of a ``Name <a@b>`` sender, "" when it is only an address (or holds one)."""
    text = str(raw or "").strip()
    name = text.split("<", 1)[0].strip().strip('"').strip() if "<" in text else ""
    name = " ".join(name.split())[:80]
    return "" if _EMAIL_RE.search(name) else name


def _label(name: str, addr: str, used: dict[str, str], key: str) -> str:
    base = sanitize_id(name)[:40].strip("-") if name else ""
    if not base or base == "unnamed":
        base = sanitize_id(addr.split("@", 1)[0])[:40].strip("-") or "sender"
    label, n = base, 2
    while used.get(label, key) != key:
        label = f"{base}-{n}"
        n += 1
    used[label] = key
    return label


_REPLY_HEAD = re.compile(
    r"^(?:on\s.{5,200}?\swrote:|el\s.{5,200}?\sescribi[óo]:|le\s.{5,200}?\sa\s[ée]crit\s?:|am\s.{5,200}?\sschrieb\s.{0,100}?:"
    r"|-{2,}\s*(?:original message|forwarded message|mensaje original|message d'origine)\s*-{2,}|_{10,})\s*$",
    re.IGNORECASE)
_OUTLOOK_FROM = re.compile(r"^(?:from|de|von|da)\s*:\s", re.IGNORECASE)
_OUTLOOK_NEXT = re.compile(r"^(?:sent|date|enviado|fecha|gesendet|datum|to|para|an|subject|asunto)\s*:", re.IGNORECASE)


def clean_body(raw: str) -> str:
    """What the sender wrote in this message: quoted lines, the reply header and everything after it, an Outlook
    ``From:/Sent:`` block and the signature delimiter's tail are cut; the rest is folded to one line and capped."""
    lines = str(raw or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept: list[str] = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if _REPLY_HEAD.match(stripped) or stripped == "--" or line.rstrip() == "-- ":
            break
        if _OUTLOOK_FROM.match(stripped) and sum(1 for nxt in lines[i + 1:i + 4] if _OUTLOOK_NEXT.match(nxt.strip())) >= 2:
            break
        if stripped.startswith(">"):
            continue
        kept.append(stripped)
    text = " ".join(" ".join(kept).split())
    return text[:MAX_TURN_CHARS].rstrip()


def _subject(raw) -> str:
    text = " ".join(str(raw or "").split())
    while True:
        stripped = re.sub(r"^(?:re|fw|fwd|rv|aw|wg|tr)\s*(?:\[\d+\])?\s*:\s*", "", text, flags=re.IGNORECASE)
        if stripped == text:
            break
        text = stripped
    return text[:120]


@dataclass
class Parsed:
    key: str                  # the app's own handle for the message; echoed back, never stored
    mid: str                  # hash of its Message-ID ("" when it has none: then the key's hash)
    refs: list[str]           # hashes: In-Reply-To then References, in order
    sender: str               # bare lower-cased address
    sender_name: str
    to: list[str]
    cc: list[str]
    subject: str
    ts: str                   # aware ISO
    labels: frozenset[str]
    headers: dict[str, str]
    kind: str
    body: str | None
    account: str
    order: int = 0
    thread: str = ""          # source id, set by grouping
    marker: str = ""
    cleaned: str = ""
    agent: bool = False
    mine: bool = False
    his_reply: bool = False
    skipped: str = ""


def _parse(row, order: int) -> Parsed:
    if not isinstance(row, dict):
        raise PayloadError("a message is an object")
    key = str(row.get("key") or "")[:200]
    if not key:
        raise PayloadError("every message names its key")
    raw_date = str(row.get("date") or "")
    ts = episode_staging.normalise_timestamp(raw_date) if re.search(r"(?:Z|[+-]\d\d:?\d\d)$", raw_date) else None
    if not ts:
        raise PayloadError("every message carries its received time with an offset")
    labels = {str(x).upper()[:32] for x in (row.get("labels") or [])[:20]}
    if row.get("junk"):
        labels.add("SPAM")
    if row.get("flagged"):
        labels.add("STARRED")
    if row.get("vip"):
        labels.add("VIP")
    if row.get("important"):
        labels.add("IMPORTANT")
    headers = {str(k).lower()[:40]: str(v)[:200] for k, v in (row.get("headers") or {}).items()} \
        if isinstance(row.get("headers"), dict) else {}
    kind = str(row.get("mailbox_kind") or row.get("mailboxKind") or "other")
    mid = _mid(row.get("message_id") or row.get("messageId"))
    irt = _ids(row.get("in_reply_to") or row.get("inReplyTo"))
    references = _ids(row.get("references"))
    refs = list(dict.fromkeys(references + irt))        # the root first: References opens with it
    sender_raw = str(row.get("sender") or "")
    body = row.get("body")
    return Parsed(
        key=key, mid=mid or _h(key), refs=refs, sender=mail_importance.address(sender_raw),
        sender_name=_name_of(sender_raw),
        to=mail_importance.addresses([str(x) for x in (row.get("to") or [])[:100]]),
        cc=mail_importance.addresses([str(x) for x in (row.get("cc") or [])[:100]]),
        subject=_subject(row.get("subject")), ts=ts, labels=frozenset(labels), headers=headers,
        kind=kind if kind in KINDS else "other", body=str(body) if isinstance(body, str) else None,
        account=str(row.get("account") or "")[:80], order=order)


# --- Threads -------------------------------------------------------------------------------------------------------


def _stored_threads(index: dict[str, episode_staging.IndexEntry]) -> list[episode_staging.IndexEntry]:
    return [e for sid, e in index.items() if sid.startswith(SOURCE_PREFIX) and not e.fm.get("source_deleted_at")]


def _group(messages: list[Parsed], stored: list[episode_staging.IndexEntry]) -> dict[str, dict]:
    """Assign each message a thread (source id). Returns ``{source_id: {"entry": stored entry or None, "messages": [...]}}``.
    Messages join when any of their ids meets; a stored thread owns every id it holds."""
    owner: dict[str, str] = {}               # id hash -> source id of a stored thread
    for e in stored:
        sid = str(e.fm.get("source_id"))
        for h in list(e.fm.get("thread_refs") or []) + list(e.fm.get("message_keys") or []):
            owner.setdefault(str(h), sid)
    parent = list(range(len(messages)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: dict[str, int] = {}
    for i, m in enumerate(messages):
        for h in [m.mid, *m.refs]:
            if h in seen:
                parent[find(i)] = find(seen[h])
            else:
                seen[h] = i
    clusters: dict[int, list[Parsed]] = {}
    for i, m in enumerate(messages):
        clusters.setdefault(find(i), []).append(m)
    entries = {str(e.fm.get("source_id")): e for e in stored}
    threads: dict[str, dict] = {}
    for members in clusters.values():
        members.sort(key=lambda m: (m.ts, m.order))
        sid = next((owner[h] for m in members for h in [m.mid, *m.refs] if h in owner), None)
        if sid is None:
            first = members[0]
            root = next((m.refs[0] for m in members if m.refs), None) or first.mid
            sid = f"{SOURCE_PREFIX}{root}"
        slot = threads.setdefault(sid, {"entry": entries.get(sid), "messages": []})
        slot["messages"].extend(members)
    return threads


@dataclass
class Plan:
    keep: list[Parsed] = field(default_factory=list)
    already: list[Parsed] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    threads: dict[str, dict] = field(default_factory=dict)
    mine: set[str] = field(default_factory=set)


def _addresses_of(accounts) -> set[str]:
    if not isinstance(accounts, list) or len(accounts) > MAX_ACCOUNTS:
        raise PayloadError(f"accounts is a list of at most {MAX_ACCOUNTS}")
    out: set[str] = set()
    for acc in accounts:
        if isinstance(acc, dict):
            out |= set(mail_importance.addresses([str(x) for x in (acc.get("addresses") or [])[:50]]))
    return out


def plan(memory_path: Path, payload: dict, *, persist: bool = True) -> Plan:
    """Decide every posted message. ``keep`` are the ones worth remembering and not yet stored; ``already`` the kept ones
    a stored thread holds (the app skips their bodies). Learns the addresses the person wrote to (Sent mailboxes)."""
    memory_path = Path(memory_path)
    rows = payload.get("messages") or []
    if not isinstance(rows, list):
        raise PayloadError("messages is a list")
    if len(rows) > MAX_MESSAGES_PER_REQUEST:
        raise PayloadError(f"at most {MAX_MESSAGES_PER_REQUEST} messages per request")
    messages = [_parse(r, i) for i, r in enumerate(rows)]
    mine = _addresses_of(payload.get("accounts") or [])
    mine |= {m.sender for m in messages if m.kind == "sent" and m.sender}
    result = Plan(mine=mine)
    with _LOCK:
        correspondents, created = _correspondents(memory_path)
        _learn(memory_path, correspondents, created,
               {a for m in messages if m.kind == "sent" for a in m.to + m.cc} - mine, persist=persist)
        with episode_staging.STAGE_LOCK:
            index, _ = episode_staging.scan(private_store.folder(memory_path))
            stored = _stored_threads(index)
            result.threads = _group(messages, stored)
    for sid, thread in result.threads.items():
        group = thread["messages"]
        for m in group:
            m.thread = sid
            # Only a Sent mailbox's message is his: a ``From:`` of his address in the Inbox is a common forgery.
            m.mine = bool(m.kind == "sent" and m.sender and m.sender in mine)
        entry = thread["entry"]
        his = any(m.mine for m in group) or bool(entry and entry.fm.get("sent_by_me"))
        held = set(entry.fm.get("message_keys") or []) if entry else set()
        for m in group:
            m.his_reply = his
            if m.mid in held:
                result.already.append(m)
                continue
            keep, why = mail_importance.decide(
                mail_importance.Message(sender=m.sender, to=m.to, cc=m.cc, labels=m.labels, headers=m.headers,
                                        thread_has_his_reply=his, sent=m.kind == "sent"),
                mine=mine, correspondents=correspondents)
            if keep:
                result.keep.append(m)
            else:
                m.skipped = why
                result.skipped[why] = result.skipped.get(why, 0) + 1
    return result


def screen(memory_path: Path, payload: dict) -> dict:
    """The headers pass: which messages to fetch the words of. Computes only; stores nothing."""
    p = plan(memory_path, payload, persist=False)
    return {"keep": [m.key for m in p.keep], "already": [m.key for m in p.already], "skipped": p.skipped,
            "seen": len(p.keep) + len(p.already) + sum(p.skipped.values())}


# --- Staging -------------------------------------------------------------------------------------------------------


@dataclass
class _Line:
    mid: str
    ts: str
    marker: str
    text: str


def _stored_lines(entry: episode_staging.IndexEntry) -> list[_Line] | None:
    """A stored thread's messages, rebuilt from its own body: ``None`` when body, keys and times disagree (the thread is
    then re-staged from what was posted alone, never from a guess)."""
    keys = entry.fm.get("message_keys")
    if not isinstance(keys, list):
        return None
    parsed = markdown_parser.parse(entry.path)
    body = parsed.body
    stamps = evidence.turn_stamps(parsed.frontmatter)
    lines = body.split("\n") if body else []
    if len(lines) != len(keys):
        return None
    out: list[_Line] = []
    offset = 0
    previous: str | None = None
    for line, key in zip(lines, keys):
        if line.startswith("speaker:"):
            head, sep, text = line[len("speaker:"):].partition(": ")
            marker = f"speaker:{head}"
        else:
            marker, sep, text = line.partition(": ")
        ts = episode_staging.normalise_timestamp((stamps.get(offset) or {}).get("ts")) or previous
        if not sep or not ts or marker not in ("user", "assistant") and not marker.startswith("speaker:"):
            return None
        out.append(_Line(str(key), ts, marker, text))
        previous = ts
        offset += len(line) + 1
    return out


def _marker(m: Parsed, used: dict[str, str], assigned: dict[str, str]) -> str:
    if m.mine:
        return "assistant" if m.agent else "user"
    key = _h(m.sender or m.key, 16)
    if key in assigned:
        return assigned[key]
    marker = "speaker:" + _label(m.sender_name, m.sender, used, key)
    assigned[key] = marker
    return marker


def stage(memory_path: Path, payload: dict, *, bank: str | None = None) -> dict:
    """The words pass: stage one episode per thread that gained a kept message. Returns the counts and the paths written
    (for the caller's one commit)."""
    memory_path = Path(memory_path)
    p = plan(memory_path, payload)
    counts = {"seen": len(p.keep) + len(p.already) + sum(p.skipped.values()), "skipped": dict(p.skipped),
              "empty": 0, "already": len(p.already)}
    drafts: list[EpisodeDraft] = []
    new_by_thread: dict[str, list[Parsed]] = {}
    for m in p.keep:
        if m.body is None:
            counts["empty"] += 1
            continue
        m.agent = bool(m.mine and _AGENT_MARK.search(m.body))
        m.cleaned = clean_body(m.body)
        if not m.cleaned:
            counts["empty"] += 1
            continue
        new_by_thread.setdefault(m.thread, []).append(m)
    episodes_dir = private_store.folder(memory_path)
    with episode_staging.STAGE_LOCK:
        index, _ = episode_staging.scan(episodes_dir)
        for sid, fresh in new_by_thread.items():
            entry = index.get(sid)
            if entry is not None and _stored_lines(entry) is None:
                counts["unreadable"] = counts.get("unreadable", 0) + 1   # left as it is, never rebuilt from a guess
                continue
            drafts.append(_draft(sid, entry, fresh, p.threads[sid]["messages"]))
        staged = episode_staging.stage(drafts, episodes_dir, bank=bank)
    counts.update(threads=len(drafts), created=staged.created, updated=staged.updated, unchanged=staged.skipped,
                  paths=staged.paths)
    return counts


def _draft(sid: str, entry, fresh: list[Parsed], group: list[Parsed]) -> EpisodeDraft:
    stored = (_stored_lines(entry) if entry else None) or []
    participants = {str(x.get("marker")): x for x in (entry.fm.get("mail_participants") or []) if isinstance(x, dict)} \
        if entry else {}
    used: dict[str, str] = {}
    assigned: dict[str, str] = {}
    for marker, part in participants.items():
        if marker.startswith("speaker:") and part.get("key"):
            used[marker[len("speaker:"):]] = str(part["key"])
            assigned[str(part["key"])] = marker
    known = {line.mid for line in stored}
    lines = list(stored)
    names: dict[str, str] = {}
    for m in sorted(fresh, key=lambda m: (m.ts, m.order)):
        if m.mid in known:
            continue
        known.add(m.mid)
        marker = _marker(m, used, assigned)
        if marker.startswith("speaker:") and m.sender_name:
            names[marker] = m.sender_name
        lines.append(_Line(m.mid, m.ts, marker, m.cleaned))
    lines.sort(key=lambda line: line.ts)             # stable: ties keep their stored then posted order
    refs: list[str] = list(entry.fm.get("thread_refs") or []) if entry else []
    for m in group:
        for h in [m.mid, *m.refs]:
            if h not in refs:
                refs.append(h)
    refs = refs[:MAX_THREAD_REFS]
    people = []
    for marker in dict.fromkeys(line.marker for line in lines if line.marker.startswith("speaker:")):
        key = next((k for k, v in assigned.items() if v == marker), "")
        name = names.get(marker) or str((participants.get(marker) or {}).get("name") or "")
        people.append({"key": key, "marker": marker, **({"name": name} if name else {})})
    first, last = lines[0].ts, lines[-1].ts
    subject = next((m.subject for m in sorted(group, key=lambda m: (m.ts, m.order)) if m.subject), "")
    title = f"Mail · {subject or '(no subject)'} · {first[:10]}"
    account = next((m.account for m in group if m.account), None) or (entry.fm.get("account") if entry else None)
    sent_by_me = any(m.mine for m in group) or bool(entry and entry.fm.get("sent_by_me")) \
        or any(line.marker in ("user", "assistant") for line in lines)
    return EpisodeDraft(
        title=title, source_id=sid, source_updated_at=last, timestamp=first, original_date=episode_ids.id_day(first),
        source=SOURCE, origin=ORIGIN, turns=[Turn(line.text, line.marker, line.ts) for line in lines],
        extra={"thread_refs": refs, "message_keys": [line.mid for line in lines], "mail_participants": people,
               "message_count": len(lines), "from_person": sum(1 for line in lines if line.marker == "user"),
               "sent_by_me": sent_by_me, **({"account": account} if account else {})},
        writer=SCRUB_WRITER)


def live_count(memory_path: Path) -> int:
    index, _ = episode_staging.scan(private_store.folder(Path(memory_path)))
    return len(_stored_threads(index))
