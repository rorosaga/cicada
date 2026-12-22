"""Per-device tokens for a server's own clients (G181 phase 2, owner ruling 1, 2026-10-16).

A second device of the person's (their Mac talking to their home server over an overlay they run) never gets the
server's master token (``$CICADA_HOME/api_token``). Each device gets its own **named, hashed, revocable** token,
issued only by an act of the person: ``cicada device add <name>`` on the server, or ``POST /devices`` with the master
token. Never automatic, never by an installer, never by a device token.

The store is G135's connector store's shape (``api/remote/store.py``), kept apart because the two mean different
things: a connector is a remote app, never trusted to edit a page and never the person's words; a device is the
person's own machine, which counts as local for the G198 trust list (owner ruling 3). ``$CICADA_HOME/devices/`` (0700)
holds ``devices.db`` (sqlite WAL, 0600), outside every bank. A token is ``cic_dev_<id>_<secret>``: the id gives an
O(1) lookup and makes the token greppable by secret scanners; the secret is 256 bits and only its sha256 is stored,
compared with ``hmac.compare_digest``, so the token exists in exactly one answer — the one that issued it. Every
column is an id, a timestamp or a count, except ``name`` (the one person-typed field: printable, at most 40
characters). A device token does not expire — the person's own machine, like the master token — and revoking it ends
it at once: the next request it signs is a 401.

How the server knows a request came through a device token: the auth dependency (``auth.require_token``) looks the
bearer up here and records the device on ``request.state.device``. Nothing a client sends in a header or a body can
claim a device; the token is the only evidence.
"""
from __future__ import annotations

import hmac
import os
import re
import secrets
import sqlite3
import string
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import private_store

PREFIX = "cic_dev_"
TOKEN_RE = re.compile(r"^cic_dev_([a-z0-9]{8})_([A-Za-z0-9_-]{43})$")
ID_RE = re.compile(r"^[a-z0-9]{8}$")
_ID_ALPHABET = string.ascii_lowercase + string.digits
NAME_MAX = 40
#: ``last_used_at`` is written at most this often per device, so a hook firing after every reply is not a write each.
TOUCH_EVERY_S = 60.0
_SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'full',
    key_thumbprint TEXT,
    key_bound_at TEXT,
    sign_jwk TEXT,
    address TEXT,
    copy_bank_id TEXT,
    copy_seq INTEGER,
    copy_at TEXT,
    is_self INTEGER NOT NULL DEFAULT 0,
    browser INTEGER NOT NULL DEFAULT 0
)"""
#: G132 phase 2 (ruling 51a, "moving the home"): what a device of the group says about itself to its home, so any
#: of them can become the home and the others can follow it — never a secret, all outside every bank:
#: ``sign_jwk`` — the PUBLIC key it signs a hand-off record with (``device_key``), set once and never moved;
#: ``address`` — where the person's other devices reach its backend (their LAN or tailnet; phase 3's relay replaces
#: it); ``copy_bank_id`` / ``copy_seq`` / ``copy_at`` — the memory it keeps a copy of, how far that copy is, and when
#: it last said so (the Sleep page's "how far behind"). ``is_self`` marks this computer's OWN row: the identity the
#: home has in its own group (made the first time it shares the registry), never listed as one of "your devices".
#: G132 phase 3b: ``relay_ed`` / ``relay_x`` — the PUBLIC halves of the keys the device uses at the relay (its frames'
#: signing key, the key its epoch keys are sealed to), so a home knows which device a relay frame came from and a new
#: home can wrap keys to every device; ``copy_head`` — the commit its copy is at (the home coalesces a lagging
#: device's deltas into one bundle from there). Ruling 51f: ``door`` — where the device's home-network door answers
#: (``sync_door``: its port, its public key and its LAN and tailnet addresses, JSON), so every device learns the
#: routes of a device that may become the home; addresses only, outside every bank, never in the telemetry ledger.
_SYNC_COLUMNS = (("sign_jwk", "TEXT"), ("address", "TEXT"), ("copy_bank_id", "TEXT"), ("copy_seq", "INTEGER"),
                 ("copy_at", "TEXT"), ("is_self", "INTEGER NOT NULL DEFAULT 0"), ("relay_ed", "TEXT"),
                 ("relay_x", "TEXT"), ("copy_head", "TEXT"), ("door", "TEXT"), ("icon", "TEXT"),
                 ("browser", "INTEGER NOT NULL DEFAULT 0"), ("presence_thumbprint", "TEXT"))
#: Ruling 111b (owner 2026-12-10): ``presence_thumbprint`` — a SECOND key of a paired phone's, which its Secure Enclave
#: uses only after Face ID or the phone's passcode. Set once by the phone (:meth:`DeviceStore.set_presence_key`); from
#: then on ``auth.PRESENCE_ROUTES`` need its signature over that very request, so the home knows the person said yes.
#: A phone left unused this long pairs again (ruling 111b): its next request is a 401 that says so. Any admitted
#: request counts as use (``touch``); a phone never used counts from its pairing.
UNUSED_PHONE_DAYS = 60
#: G187: ``browser`` marks a web browser paired with the web UI (`routers/web_ui`, `POST /pair` with ``browser``). A
#: browser reaches this API and nothing else: it sends no capture through the home-network door and keeps no copy, so
#: pairing one shares nothing (``sync_net._door_wanted`` passes over it) and it wears the globe in Devices.
#: G212 (owner 2026-10-29): a **key-bound** device's token works only with a proof signed by the device's own key
#: (``device_proof``, RFC 9449's shape). ``key_thumbprint`` is that public key's RFC 7638 thumbprint — a hash of a
#: public key, never a secret — set at pairing (the redeem carried a proof) or once by the device itself
#: (:meth:`DeviceStore.bind_key`); NULL = not yet key-bound, the bearer token alone, as every device was before.
#: G212 (owner 2026-10-22): what a device token may do. ``full`` — every route but the master-only ones (ruling 28,
#: what `cicada device add` and a computer's pairing issue); ``capture`` — a phone's: send links and notes, read back
#: its own recent captures, nothing else (``auth.CAPTURE_ROUTES``). A row from before the column is ``full``.
KINDS = ("full", "capture")
#: What a paired phone may do, in the person's words, said wherever one is paired (`cicada device pair`, `cicada setup`;
#: the Mac's pairing sheet has its own line, `Copy.DevicesPage.phoneCan`). G212: "links and notes only" outlived its
#: truth by six rulings. Each part names the routes it covers, and `test_phone_can_words.py` fails when
#: `auth.CAPTURE_ROUTES` gains one no part names, so the sentence moves with the access.
PHONE_CAN = (
    ("send links, notes and files", ("/sources/save", "/capture/")),
    ("read and search every page", ("/capture/pages/", "/capture/memory", "/capture/find")),
    ("ask your memory", ("/capture/ask",)),
    ("answer questions and reminders", ("/inbox/", "/reminders")),
    ("run Sleep and change its schedule and engine", ("/sleep/", "/providers")),
    ("change your name and profile", ("/settings/owner",)),
    ("approve or remove connected apps", ("/remote/",)),
    ("connect sources", ("/sources/connectors", "/sources/github/")),
)


def phone_can() -> str:
    """"It can send links, …, and connect sources, until you remove it." """
    parts = [words for words, _ in PHONE_CAN]
    return f"It can {', '.join(parts[:-1])} and {parts[-1]}, until you remove it."
#: G212: one-time pairing codes. A code is the credential a new device (a phone, another machine) trades ONCE for its
#: own device token; only its sha256 is kept, it lives ten minutes, and it is spent by the first redeem that names it.
_PAIRING_SCHEMA = """
CREATE TABLE IF NOT EXISTS pairings (
    id TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    cancelled_at TEXT,
    device_id TEXT,
    kind TEXT NOT NULL DEFAULT 'capture'
)"""
#: Unambiguous when read off a screen or typed: no I, L, O, 0 or 1. 31 symbols, 8 of them: about 40 bits — with a
#: ten-minute life, single use and a wrong-code bucket at the door, out of reach of guessing.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
PAIRING_TTL_S = 600
MAX_OPEN_PAIRINGS = 5


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    created_at: str
    revoked_at: str | None = None
    last_used_at: str | None = None
    use_count: int = 0
    kind: str = "full"
    key_thumbprint: str | None = None
    key_bound_at: str | None = None
    sign_jwk: str | None = None
    address: str | None = None
    copy_bank_id: str | None = None
    copy_seq: int | None = None
    copy_at: str | None = None
    is_self: bool = False
    relay_ed: str | None = None
    relay_x: str | None = None
    copy_head: str | None = None
    door: str | None = None
    #: The picture the person chose for this device in Settings > Devices (one of :data:`ICONS`); None = the default
    #: :func:`default_icon` picks. Carried in the registry, so every device of the group shows the same one.
    icon: str | None = None
    #: G187: a browser paired with the web UI (see ``browser`` above).
    browser: bool = False
    presence_thumbprint: str | None = None

    @property
    def active(self) -> bool:
        return self.revoked_at is None

    @property
    def key_bound(self) -> bool:
        return bool(self.key_thumbprint)

    def lapsed(self, now: datetime | None = None) -> bool:
        """A phone unused for :data:`UNUSED_PHONE_DAYS`. Never a computer: its hooks run with nobody to pair it again."""
        if self.kind != "capture":
            return False
        try:
            last = datetime.fromisoformat((self.last_used_at or self.created_at).replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            return False
        last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
        return (now or datetime.now(timezone.utc)) - last > timedelta(days=UNUSED_PHONE_DAYS)

    def wire(self) -> dict:
        # The thumbprint itself stays here: the wire says only whether the device is bound, and since when.
        return {"id": self.id, "name": self.name, "createdAt": self.created_at, "revokedAt": self.revoked_at,
                "lastUsedAt": self.last_used_at, "useCount": self.use_count, "active": self.active,
                "kind": self.kind, "keyBound": self.key_bound, "keyBoundAt": self.key_bound_at,
                "faceIdChecked": bool(self.presence_thumbprint), "lapsed": self.active and self.lapsed(),
                "icon": resolved_icon(self.icon or ("globe" if self.browser else None), kind=self.kind, name=self.name),
                # G187: present only on a browser's row, so every other device keeps the shape its clients pinned.
                **({"browser": True} if self.browser else {})}


#: The pictures a device can carry (owner 2026-12-04: "use the icons that rex uses for computer, machines"): Rex's
#: Edit Host picker, in its order, then a phone and a tablet for the paired phones. SF Symbols names, so the Mac app
#: and the phone draw the same symbol; never a free string on the wire.
ICONS = ("globe", "server.rack", "cloud", "macbook", "macmini", "macstudio", "desktopcomputer", "iphone", "ipad")


def clean_icon(raw: str | None) -> str | None:
    """One of :data:`ICONS`, or None for "the default"; ``ValueError`` for anything else."""
    if raw is None or raw == "":
        return None
    if raw not in ICONS:
        raise ValueError("Pick one of the listed pictures.")
    return raw


def default_icon(*, kind: str = "full", name: str = "") -> str:
    """The picture a device shows until the person picks one: a phone's capture token is a phone (a tablet when its
    name says so); a computer is read from the words of the name it was given, else a MacBook, the common case."""
    words = (name or "").casefold()
    if kind == "capture":
        return "ipad" if "ipad" in words else "iphone"
    for hint, icon in (("ipad", "ipad"), ("iphone", "iphone"), ("phone", "iphone"), ("mini", "macmini"),
                       ("studio", "macstudio"), ("imac", "desktopcomputer"), ("server", "server.rack"),
                       ("cloud", "cloud"), ("vps", "cloud")):
        if hint in words:
            return icon
    return "macbook"


def resolved_icon(chosen: str | None, *, kind: str = "full", name: str = "") -> str:
    return chosen if chosen in ICONS else default_icon(kind=kind, name=name)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _hash(secret: str) -> str:
    from api.services import auth

    return auth.hash_token(secret)


def clean_name(raw: str | None) -> str:
    """The person's name for the device: printable, trimmed, at most 40 characters; ``ValueError`` when empty."""
    name = "".join(ch for ch in (raw or "") if ch.isprintable()).strip()[:NAME_MAX].strip()
    if not name:
        raise ValueError("Give the device a name (for example, the laptop it is).")
    return name


def store_dir() -> Path:
    path = private_store.home("devices")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _row(row: sqlite3.Row) -> Device:
    keys = row.keys()
    return Device(id=row["id"], name=row["name"], created_at=row["created_at"], revoked_at=row["revoked_at"],
                  last_used_at=row["last_used_at"], use_count=int(row["use_count"] or 0),
                  kind=row["kind"] if "kind" in keys and row["kind"] in KINDS else "full",
                  key_thumbprint=row["key_thumbprint"] if "key_thumbprint" in keys else None,
                  key_bound_at=row["key_bound_at"] if "key_bound_at" in keys else None,
                  sign_jwk=row["sign_jwk"] if "sign_jwk" in keys else None,
                  address=row["address"] if "address" in keys else None,
                  copy_bank_id=row["copy_bank_id"] if "copy_bank_id" in keys else None,
                  copy_seq=row["copy_seq"] if "copy_seq" in keys else None,
                  copy_at=row["copy_at"] if "copy_at" in keys else None,
                  is_self=bool(row["is_self"]) if "is_self" in keys else False,
                  relay_ed=row["relay_ed"] if "relay_ed" in keys else None,
                  relay_x=row["relay_x"] if "relay_x" in keys else None,
                  copy_head=row["copy_head"] if "copy_head" in keys else None,
                  door=row["door"] if "door" in keys else None,
                  icon=row["icon"] if "icon" in keys and row["icon"] in ICONS else None,
                  browser=bool(row["browser"]) if "browser" in keys else False,
                  presence_thumbprint=row["presence_thumbprint"] if "presence_thumbprint" in keys else None)


#: Stores whose schema this process already made or migrated, by path — so the auth gate, which opens the store on
#: every device request, runs its DDL once per process instead of once per request (measured: the store's verify
#: p95 0.98 → 0.57 ms, 2026-10-29). A store file that disappears (a test's tmp dir, a wiped home) is made again.
_READY: set[str] = set()
_ready_lock = threading.Lock()
#: ``devices.db`` holds token hashes (``home_areas.KEYS_INSIDE``): its own file, never sealed with the memory.
_KEY_FILE = "the paired devices' tokens keep their own database (home_areas.KEYS_INSIDE)"


_touched: dict[str, float] = {}
_touch_guard = threading.Lock()


class DeviceStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else store_dir() / "devices.db"
        key = str(self.path)
        if key in _READY and self.path.exists():
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.path.exists():
            # 0600 before sqlite opens it, so the -wal/-shm sidecars inherit it (the connector store's lesson).
            with private_store.raw(_KEY_FILE):
                os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600))
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(_SCHEMA)
            db.execute(_PAIRING_SCHEMA)
            # G212 (owner 2026-10-22): a store made before device kinds gains the column; every old device is full,
            # and an old waiting code mints a full device, as it would have when it was made.
            for table, default in (("devices", "full"), ("pairings", "full")):
                if "kind" not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN kind TEXT NOT NULL DEFAULT '{default}'")
            # G212 (2026-10-29): a store from before key binding gains the two columns; every old device is not yet
            # key-bound and keeps working with its bearer token exactly as before.
            have = {r["name"] for r in db.execute("PRAGMA table_info(devices)")}
            for column in ("key_thumbprint", "key_bound_at"):
                if column not in have:
                    db.execute(f"ALTER TABLE devices ADD COLUMN {column} TEXT")
            # G132 phase 2: a store from before the home could move gains what a device says about itself.
            for column, decl in _SYNC_COLUMNS:
                if column not in have:
                    db.execute(f"ALTER TABLE devices ADD COLUMN {column} {decl}")
        with _ready_lock:
            _READY.add(key)

    @contextmanager
    def _db(self):
        with private_store.raw(_KEY_FILE):
            conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def create(self, name: str) -> tuple[Device, str]:
        """Issue a token for a device the person named. The token is returned once and never stored."""
        clean = clean_name(name)
        secret = secrets.token_urlsafe(32)
        with self._db() as db:
            while True:
                device_id = "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))
                if db.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone() is None:
                    break
            db.execute("INSERT INTO devices (id, name, token_hash, created_at) VALUES (?, ?, ?, ?)",
                       (device_id, clean, _hash(secret), _now()))
        return self.get(device_id), f"{PREFIX}{device_id}_{secret}"

    def get(self, device_id: str) -> Device | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        return _row(row) if row else None

    def list(self, *, include_self: bool = False) -> list[Device]:
        """The person's devices, newest first. This computer's own row (``is_self``, G132 phase 2) is not one of
        them unless ``include_self``."""
        with self._db() as db:
            rows = db.execute("SELECT * FROM devices ORDER BY created_at DESC, id").fetchall()
        return [d for d in (_row(r) for r in rows) if include_self or not d.is_self]

    # ── G132 phase 2: the registry every full device shares ─────────────────────

    def own(self) -> Device | None:
        """This computer's own active row, or None."""
        with self._db() as db:
            row = db.execute("SELECT * FROM devices WHERE is_self=1 AND revoked_at IS NULL "
                             "ORDER BY created_at DESC LIMIT 1").fetchone()
        return _row(row) if row else None

    def make_own(self, name: str, sign_jwk: dict) -> tuple[Device, str]:
        """Issue this computer's OWN row and token (a home's identity in its own group): the token is what it sends
        once it is a copy of another home. Any older own row is revoked (its token is gone with it)."""
        import json as _json

        device, token = self.create(name)
        with self._db() as db:
            db.execute("UPDATE devices SET revoked_at=COALESCE(revoked_at, ?) WHERE is_self=1 AND id<>?",
                       (_now(), device.id))
            db.execute("UPDATE devices SET is_self=1, sign_jwk=? WHERE id=?",
                       (_json.dumps(sign_jwk, sort_keys=True), device.id))
        return self.get(device.id), token

    def announce(self, device_id: str, *, sign_jwk: dict | None = None, address: str | None = None,
                 bank_id: str | None = None, seq: int | None = None, head: str | None = None,
                 door: dict | None = None) -> Device:
        """What a device says about itself (``POST /sync/devices/me``): its signing key — set once; another key is
        ``ValueError``, a new key is a new pairing — where it is reached, and the copy it keeps. ``KeyError`` for an
        unknown or revoked device."""
        import json as _json

        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            if row is None or row["revoked_at"]:
                raise KeyError(device_id)
            if sign_jwk is not None:
                wanted = _json.dumps(sign_jwk, sort_keys=True)
                if row["sign_jwk"] and row["sign_jwk"] != wanted:
                    raise ValueError("This device already signs with another key. Pair it again for a new key.")
                db.execute("UPDATE devices SET sign_jwk=? WHERE id=?", (wanted, device_id))
            if address is not None:
                db.execute("UPDATE devices SET address=? WHERE id=?", (address or None, device_id))
            if bank_id is not None:
                db.execute("UPDATE devices SET copy_bank_id=?, copy_seq=?, copy_at=? WHERE id=?",
                           (bank_id, seq, _now(), device_id))
            if head is not None:
                db.execute("UPDATE devices SET copy_head=? WHERE id=?", (head or None, device_id))
            if door is not None:
                wanted = _json.dumps(door, sort_keys=True) if door else None
                if row["door"] != wanted:
                    db.execute("UPDATE devices SET door=? WHERE id=?", (wanted, device_id))
        return self.get(device_id)

    def set_relay_key(self, device_id: str, ed: str, x: str) -> Device:
        """G132 phase 3b: the device's relay keys (public halves), set at pairing or enrolment. A device that already
        has other keys keeps the new ones only through a new pairing (``ValueError``)."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            if row is None or row["revoked_at"]:
                raise KeyError(device_id)
            if row["relay_ed"] and row["relay_ed"] != ed:
                raise ValueError("This device already has other relay keys. Pair it again for new ones.")
            db.execute("UPDATE devices SET relay_ed=?, relay_x=? WHERE id=?", (ed, x, device_id))
        return self.get(device_id)

    def by_relay_key(self, ed: str) -> Device | None:
        """The ACTIVE device whose relay signing key is ``ed`` (a frame's verified sender), else None."""
        with self._db() as db:
            row = db.execute("SELECT * FROM devices WHERE relay_ed=? AND revoked_at IS NULL", (ed,)).fetchone()
        return _row(row) if row else None

    def export(self) -> list[dict]:
        """Every row, revoked ones too, as the registry a full device mirrors (``GET /sync/devices``): ids, names,
        times, the token's sha256 (a verifier of a 256-bit secret, never the token), the bound key's thumbprint, the
        signing key's public half, the address. Never a pairing code."""
        with self._db() as db:
            rows = db.execute("SELECT * FROM devices ORDER BY created_at, id").fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]

    def import_rows(self, rows: list[dict], *, me: str | None = None) -> int:
        """Take the group's registry (the new home's step, G132 phase 2): every row upserted by id; a revoke is never
        undone; ``is_self`` is this computer's own row only (``me``). Returns how many rows it took."""
        cols = ("id", "name", "token_hash", "created_at", "revoked_at", "last_used_at", "use_count", "kind",
                "key_thumbprint", "key_bound_at", "sign_jwk", "address", "copy_bank_id", "copy_seq", "copy_at",
                "relay_ed", "relay_x", "copy_head", "door", "icon", "browser", "presence_thumbprint")
        taken = 0
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if me:
                db.execute("UPDATE devices SET is_self=0 WHERE id<>?", (me,))
            for r in rows or ():
                if not isinstance(r, dict) or not ID_RE.match(str(r.get("id") or "")) or not r.get("token_hash"):
                    continue
                values = [r.get(c) for c in cols]
                kind_at = cols.index("kind")
                values[kind_at] = values[kind_at] if values[kind_at] in KINDS else "full"
                values[cols.index("use_count")] = int(r.get("use_count") or 0)
                values[cols.index("browser")] = 1 if r.get("browser") else 0     # a registry from before G187 has none
                if not values[cols.index("created_at")]:
                    values[cols.index("created_at")] = _now()
                if not values[cols.index("name")]:
                    values[cols.index("name")] = "device"
                here = db.execute("SELECT revoked_at FROM devices WHERE id=?", (r["id"],)).fetchone()
                if here is not None and here["revoked_at"]:
                    values[cols.index("revoked_at")] = here["revoked_at"]       # a revoke is never undone
                db.execute(f"INSERT OR REPLACE INTO devices ({', '.join(cols)}, is_self) VALUES "
                           f"({', '.join('?' for _ in cols)}, ?)", (*values, 1 if r["id"] == me else 0))
                taken += 1
        return taken

    def verify(self, token: str | None) -> Device | None:
        """The active device a token belongs to, else None — malformed, unknown, a wrong secret for a real id and a
        revoked device all answer None (the gate says nothing more to a stranger)."""
        device = self._holder(token)
        return device if device is not None and device.active else None

    def removed(self, token: str | None) -> Device | None:
        """The removed device this very token was issued to, else None (G279: only its holder is told)."""
        device = self._holder(token)
        return device if device is not None and device.revoked_at else None

    def _holder(self, token: str | None) -> Device | None:
        match = TOKEN_RE.match(token or "")
        if not match:
            return None
        device_id, secret = match.groups()
        with self._db() as db:
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if row is None or not hmac.compare_digest(row["token_hash"], _hash(secret)):
            return None
        return _row(row)

    def touch(self, device_id: str) -> None:
        """Record a use, at most once a minute per device (never on the request's critical path for long)."""
        now = time.monotonic()
        with _touch_guard:
            if now - _touched.get(device_id, -TOUCH_EVERY_S) < TOUCH_EVERY_S:
                return
            _touched[device_id] = now
        try:
            with self._db() as db:
                db.execute("UPDATE devices SET last_used_at=?, use_count=use_count+1 WHERE id=?", (_now(), device_id))
        except sqlite3.Error:
            pass

    def relabel(self, device_id: str, *, name: str | None = None, icon: str | None = None,
                set_icon: bool = False) -> Device:
        """The person's Edit sheet (owner 2026-12-04): a new name, a new picture, or both. ``KeyError`` for an unknown
        or revoked device, ``ValueError`` for an empty name or a picture not in :data:`ICONS`. ``set_icon`` tells
        "back to the default" (``icon=None``) from "picture untouched"."""
        device = self.get(device_id) if ID_RE.match(device_id or "") else None
        if device is None or not device.active:
            raise KeyError(device_id)
        clean = clean_name(name) if name is not None else device.name
        chosen = clean_icon(icon) if set_icon else device.icon
        with self._db() as db:
            db.execute("UPDATE devices SET name=?, icon=? WHERE id=?", (clean, chosen, device_id))
        return self.get(device_id)

    def revoke(self, device_id: str) -> Device:
        if not ID_RE.match(device_id or "") or self.get(device_id) is None:
            raise KeyError(device_id)
        with self._db() as db:
            db.execute("UPDATE devices SET revoked_at=COALESCE(revoked_at, ?) WHERE id=?", (_now(), device_id))
        return self.get(device_id)


    def bind_key(self, device_id: str, key_thumbprint: str, *, narrow_to: str | None = None) -> tuple[Device, bool]:
        """Bind a device that is not yet key-bound to its key, once (2026-10-29: an already-paired phone upgrades by
        itself). ``(device, changed)``. Binding the key it already has is a no-op; another key is ``ValueError`` — a
        bound device never moves to a new key, a new key is a new pairing. ``narrow_to="capture"`` also narrows a
        full device to capture-only (a device may lower its own rights, never raise them). ``KeyError`` for an
        unknown or revoked device."""
        if not key_thumbprint or narrow_to not in (None, "capture"):
            raise ValueError("bad binding")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            if row is None or row["revoked_at"]:
                raise KeyError(device_id)
            if row["kind"] != "capture" and narrow_to != "capture":
                raise FullDeviceKey()
            current = row["key_thumbprint"]
            if current and not hmac.compare_digest(current, key_thumbprint):
                raise ValueError("This device is already bound to another key. Pair it again for a new key.")
            changed = False
            if not current:
                db.execute("UPDATE devices SET key_thumbprint=?, key_bound_at=? WHERE id=?",
                           (key_thumbprint, _now(), device_id))
                changed = True
            if narrow_to == "capture" and row["kind"] != "capture":
                db.execute("UPDATE devices SET kind='capture' WHERE id=?", (device_id,))
                changed = True
        return self.get(device_id), changed

    def set_presence_key(self, device_id: str, thumbprint: str) -> tuple[Device, bool]:
        """Keep the phone's Face ID key, once (ruling 111b). ``(device, changed)``; another key later is ``ValueError``,
        as :meth:`bind_key` says: whoever holds the phone's token must not be able to swap the check for their own."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            if row is None or row["revoked_at"]:
                raise KeyError(device_id)
            if row["kind"] != "capture" or not row["key_thumbprint"]:
                raise ValueError("Only a phone already tied to its own key can add its Face ID key.")
            current = row["presence_thumbprint"]
            if current and not hmac.compare_digest(current, thumbprint):
                raise ValueError("This phone already has a Face ID key. Pair it again for a new one.")
            if not current:
                db.execute("UPDATE devices SET presence_thumbprint=? WHERE id=?", (thumbprint, device_id))
        return self.get(device_id), not current

    # ── G212: pairing ──────────────────────────────────────────────────────────

    def create_pairing(self, *, now: datetime | None = None, kind: str = "capture") -> tuple[Pairing, str]:
        """A one-time code for a new device, shown on the person's own screen (a QR or the letters). Returns the
        pairing and the code — the code is in this one answer only. At most five wait at a time. ``kind`` is what the
        device it mints may do (``KINDS``; a phone's default is ``capture``, owner 2026-10-22)."""
        if kind not in KINDS:
            raise ValueError("kind must be 'capture' or 'full'")
        now = now or datetime.now(timezone.utc)
        stamp = now.replace(microsecond=0).isoformat()
        with self._db() as db:
            open_count = db.execute(
                "SELECT COUNT(*) FROM pairings WHERE used_at IS NULL AND cancelled_at IS NULL AND expires_at > ?",
                (stamp,)).fetchone()[0]
            if open_count >= MAX_OPEN_PAIRINGS:
                raise ValueError("Five pairing codes already wait; cancel one or let it expire.")
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
            while True:
                pairing_id = "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))
                if db.execute("SELECT 1 FROM pairings WHERE id=?", (pairing_id,)).fetchone() is None:
                    break
            expires = (now + timedelta(seconds=PAIRING_TTL_S)).replace(microsecond=0).isoformat()
            db.execute("INSERT INTO pairings (id, code_hash, created_at, expires_at, kind) VALUES (?, ?, ?, ?, ?)",
                       (pairing_id, _hash(normalize_code(code)), stamp, expires, kind))
        return self.pairing(pairing_id, now=now), f"{code[:4]}-{code[4:]}"

    def pairing(self, pairing_id: str, *, now: datetime | None = None) -> Pairing | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM pairings WHERE id=?", (pairing_id,)).fetchone()
        return _pairing(row, now or datetime.now(timezone.utc)) if row else None

    def cancel_pairing(self, pairing_id: str) -> Pairing:
        if not ID_RE.match(pairing_id or "") or self.pairing(pairing_id) is None:
            raise KeyError(pairing_id)
        with self._db() as db:
            db.execute("UPDATE pairings SET cancelled_at=COALESCE(cancelled_at, ?) WHERE id=? AND used_at IS NULL",
                       (_now(), pairing_id))
        return self.pairing(pairing_id)

    def redeem(self, code: str, name: str, *, now: datetime | None = None, key_thumbprint: str | None = None,
               kind: str | None = None, pairing_id: str | None = None, browser: bool = False) -> tuple[Device, str]:
        """Spend a code: the device the new machine named is issued its own token. ``KeyError`` for a code that
        matches nothing waiting — unknown, used, cancelled and expired all look the same to the asker. The code is
        spent in the same statement that checks it, so two redeems of one code make one device.

        ``key_thumbprint`` (2026-10-29): the redeem carried a proof of the device's own key, so the token is born
        key-bound. ``kind``: what the device asks to be — it may only **narrow** the code (a phone asking for
        ``capture`` on a computer's code gets a capture token), never widen it. ``browser`` (G187): the web UI's own
        redeem; the device row says it is a browser.

        Over the sealed door (``pairing_id``, which hands out no token), a phone that holds its key already and pairs
        again keeps its row: one phone is one row, removing it removes all of it, and whatever the phone held before
        goes on working if it never hears this answer."""
        clean = clean_name(name)
        if kind is not None and kind not in KINDS:
            raise ValueError("kind must be 'capture' or 'full'")
        requested = kind
        normal = normalize_code(code)
        if len(normal) != CODE_LENGTH or any(ch not in CODE_ALPHABET for ch in normal):
            raise KeyError("code")
        stamp = (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            # Ruling 51f: a door pairing's secret redeems only its own pairing's code (``pairing_id``).
            only = " AND id=?" if pairing_id else ""
            spent = db.execute(
                "UPDATE pairings SET used_at=? WHERE code_hash=? AND used_at IS NULL AND cancelled_at IS NULL "
                "AND expires_at > ?" + only, (stamp, _hash(normal), stamp) + ((pairing_id,) if pairing_id else ())
            ).rowcount
            if spent != 1:
                raise KeyError("code")
            row = db.execute("SELECT id, kind FROM pairings WHERE code_hash=?", (_hash(normal),)).fetchone()
            kind = row["kind"] if row["kind"] in KINDS else "capture"
            if requested == "capture":
                kind = "capture"
            if key_thumbprint and kind == "full":
                raise FullDeviceKey()   # raised inside the transaction: the code is not spent
            known = db.execute(
                "SELECT id FROM devices WHERE key_thumbprint=? AND kind='capture' AND revoked_at IS NULL "
                "ORDER BY created_at LIMIT 1", (key_thumbprint,)).fetchone() if pairing_id and key_thumbprint else None
            secret = None if known else secrets.token_urlsafe(32)
            if known:
                device_id = known["id"]
                db.execute("UPDATE devices SET name=?, last_used_at=? WHERE id=?", (clean, _now(), device_id))
            else:
                while True:
                    device_id = "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))
                    if db.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone() is None:
                        break
                bound_at = _now() if key_thumbprint else None
                db.execute("INSERT INTO devices (id, name, token_hash, created_at, kind, key_thumbprint, key_bound_at, "
                           "browser) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                           (device_id, clean, _hash(secret), _now(), kind, key_thumbprint or None, bound_at,
                            1 if browser else 0))
            db.execute("UPDATE pairings SET device_id=? WHERE id=?", (device_id, row["id"]))
        return self.get(device_id), f"{PREFIX}{device_id}_{secret}" if secret else ""


class FullDeviceKey(ValueError):
    """A key binding asked for a ``full`` device (review 2026-10-29): refused until a computer's clients can all sign."""


@dataclass(frozen=True)
class Pairing:
    id: str
    created_at: str
    expires_at: str
    state: str   # waiting | paired | cancelled | expired
    device_id: str | None = None
    kind: str = "capture"

    def wire(self) -> dict:
        return {"id": self.id, "createdAt": self.created_at, "expiresAt": self.expires_at, "state": self.state,
                "deviceId": self.device_id, "kind": self.kind}


def normalize_code(raw: str | None) -> str:
    """What a person may type or a QR may carry — any case, with a dash or spaces — reduced to the code itself."""
    return "".join(ch for ch in str(raw or "").upper() if ch.isalnum())


def _pairing(row: sqlite3.Row, now: datetime) -> Pairing:
    if row["used_at"]:
        state = "paired"
    elif row["cancelled_at"]:
        state = "cancelled"
    elif datetime.fromisoformat(row["expires_at"]) <= now:
        state = "expired"
    else:
        state = "waiting"
    return Pairing(id=row["id"], created_at=row["created_at"], expires_at=row["expires_at"], state=state,
                   device_id=row["device_id"], kind=row["kind"] if row["kind"] in KINDS else "capture")


def store() -> DeviceStore:
    """The store under the current ``$CICADA_HOME`` — resolved per call, never cached across a home change."""
    return DeviceStore()


def looks_like(token: str | None) -> bool:
    return bool(token) and str(token).startswith(PREFIX)
