"""Where remote connectors live (G135 R-R3, R-R30, R-R31): machine-global,
outside every bank, private to this user.

`~/.cicada/remote/` (0700) holds `connectors.db` (sqlite WAL, 0600) and
`settings.json` (0600). A token is `cic_rc_<id>_<secret>`: the id gives an O(1)
lookup and makes the token greppable by secret scanners. The secret is 256
bits and only its sha256 is stored, compared with `hmac.compare_digest`, so the
token exists in exactly one HTTP response — the one that created or rotated
it. Every column is an id, an enum or a timestamp, except `label` (the one
owner-typed field: printable, at most 40 characters) and `last_client` (a
self-reported client name, display only: at most 64 safe characters). A
connector follows the active bank, the stdio server's own rule; pinning a
bank is a later slice.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import sqlite3
import string
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from api.remote import catalog
from api.services import private_store

_ID_ALPHABET = string.ascii_lowercase + string.digits
_CLIENT_UNSAFE = re.compile(r"[^A-Za-z0-9 ._()/-]")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS connectors (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    app TEXT NOT NULL,
    scopes TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT,
    last_used_at TEXT,
    last_client TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    auth TEXT NOT NULL DEFAULT 'link',
    approved_device TEXT
)"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()


def _hash(secret: str) -> str:
    from api.services import auth

    return auth.hash_token(secret)


def remote_dir() -> Path:
    path = private_store.home("remote")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _clean_label(raw: str | None, app: str) -> str:
    label = "".join(ch for ch in (raw or "") if ch.isprintable()).strip()[:40]
    return label or catalog.APPS[app].label


def _clean_client(raw: str | None) -> str | None:
    if not raw:
        return None
    return _CLIENT_UNSAFE.sub("", str(raw))[:64].strip() or None


def _row(row: sqlite3.Row) -> catalog.Connector:
    return catalog.Connector(
        id=row["id"], label=row["label"], app=row["app"],
        scopes=catalog.clean_scopes((row["scopes"] or "").split(",")),
        created_at=row["created_at"], expires_at=row["expires_at"], revoked_at=row["revoked_at"],
        last_used_at=row["last_used_at"], last_client=row["last_client"], use_count=int(row["use_count"] or 0),
        auth=(row["auth"] if "auth" in row.keys() and row["auth"] in ("oauth", "api") else "link"),
        approved_device=row["approved_device"] if "approved_device" in row.keys() else None,
    )


class ConnectorStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else remote_dir() / "connectors.db"
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        if not private_store.exists(self.path):
            # Created 0600 BEFORE sqlite opens it: SQLite gives the -wal and
            # -shm files the main file's mode, so a chmod after the first
            # connect leaves that connection's sidecars at the umask's 0644
            # (measured). An empty file is a valid empty db.
            private_store.touch(self.path)
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(_SCHEMA)
            # Ruling 32: a store made before OAuth gains the column; every old row is a link connector.
            columns = {r["name"] for r in db.execute("PRAGMA table_info(connectors)")}
            if "auth" not in columns:
                db.execute("ALTER TABLE connectors ADD COLUMN auth TEXT NOT NULL DEFAULT 'link'")
            # Ruling 103: a sign-in a paired phone approved names that phone (its device id); the Mac's own leave it empty.
            if "approved_device" not in columns:
                db.execute("ALTER TABLE connectors ADD COLUMN approved_device TEXT")

    @contextmanager
    def _db(self):
        conn = private_store.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def create(self, *, app: str, label: str | None, scopes, expires_in_days: int,
               now: datetime | None = None, auth: str = "link",
               approved_device: str | None = None) -> tuple[catalog.Connector, str]:
        """Every connector expires (R-R3, spec Decision 4: 7/30/90 days). A
        "no expiry" choice shipped in Task 7 and was taken out at the final
        review: a leaked secret link would have worked until someone thought
        to revoke it, which is exactly what "expiring" in the spec rules out."""
        if app not in catalog.APPS:
            raise ValueError(f"unknown app {app!r}")
        wanted = [str(s) for s in (scopes or [])]
        clean = catalog.clean_scopes(wanted)
        if not clean or len(clean) != len(set(wanted)):
            raise ValueError("scopes must be a non-empty subset of " + ", ".join(catalog.SCOPES))
        if expires_in_days not in catalog.EXPIRY_CHOICES:
            raise ValueError("expiresInDays must be 7, 30 or 90")
        now = now or _now()
        secret = secrets.token_urlsafe(32)
        # An OAuth connector has no link secret at all: its stored hash is a value no sha256 can equal, so no
        # `cic_rc_` token ever reaches it; its app holds access and refresh tokens instead (`api/remote/oauth.py`).
        if auth not in ("link", "oauth", "api"):
            raise ValueError(f"unknown auth {auth!r}")
        if auth == "api" and not "".join(ch for ch in (label or "") if ch.isprintable()).strip():
            raise ValueError("Name the agent this token is for.")
        token_hash = _hash(secret) if auth in ("link", "api") else "oauth:" + secrets.token_hex(16)
        with self._db() as db:
            while True:
                connector_id = "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))
                if db.execute("SELECT 1 FROM connectors WHERE id=?", (connector_id,)).fetchone() is None:
                    break
            db.execute(
                "INSERT INTO connectors (id, label, app, scopes, token_hash, created_at, expires_at, auth, "
                "approved_device) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (connector_id, _clean_label(label, app), app, ",".join(sorted(clean)), token_hash, _iso(now),
                 _iso(now + timedelta(days=expires_in_days)), auth, approved_device),
            )
        token = {"link": f"cic_rc_{connector_id}_{secret}", "api": f"cic_api_{connector_id}_{secret}"}.get(auth, "")
        return self.get(connector_id), token

    def create_oauth(self, *, app: str, label: str | None, scopes, expires_in_days: int,
                     now: datetime | None = None, approved_device: str | None = None) -> catalog.Connector:
        """A connector an app signed in to (ruling 32): the same row, scopes and expiry as a link connector, so
        revoking it in Settings ends every token its app holds. ``approved_device``: the paired phone that approved it
        (ruling 103), else None for the Mac."""
        connector, _ = self.create(app=app, label=label, scopes=scopes, expires_in_days=expires_in_days,
                                   now=now, auth="oauth", approved_device=approved_device)
        return connector

    def get(self, connector_id: str) -> catalog.Connector | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM connectors WHERE id=?", (connector_id,)).fetchone()
        return _row(row) if row else None

    def list(self) -> list[catalog.Connector]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM connectors ORDER BY created_at DESC, id").fetchall()
        return [_row(r) for r in rows]

    def verify(self, token: str | None, now: datetime | None = None) -> tuple[catalog.Connector | None, str]:
        """``(connector, "ok")``; ``(connector, "revoked"|"expired")`` for a real
        but dead token (the gate needs the id for the ledger); ``(None,
        "malformed"|"unknown")`` otherwise. A wrong secret for a real id is
        ``unknown`` — the gate says nothing more to a stranger."""
        return self._verify(token, catalog.TOKEN_RE, ("link",), now)

    def verify_agent(self, token: str | None, now: datetime | None = None) -> tuple[catalog.Connector | None, str]:
        """G213: the `/v1` agent API's check — an agent token (``cic_api_``) or a link connector's secret
        (``cic_rc_``), in :meth:`verify`'s vocabulary. A signed-in app's ``cic_at_`` is the listener's to check
        (its audience is the public base)."""
        if (token or "").startswith("cic_api_"):
            return self._verify(token, catalog.API_TOKEN_RE, ("api",), now)
        return self._verify(token, catalog.TOKEN_RE, ("link",), now)

    def _verify(self, token, pattern, kinds, now):
        match = pattern.match(token or "")
        if not match:
            return None, "malformed"
        connector_id, secret = match.groups()
        with self._db() as db:
            row = db.execute("SELECT * FROM connectors WHERE id=?", (connector_id,)).fetchone()
        if row is None or not hmac.compare_digest(row["token_hash"], _hash(secret)):
            return None, "unknown"
        connector = _row(row)
        if connector.auth not in kinds:
            # An agent token never opens `/mcp`, and a `cic_rc_` spelling of an agent row's secret is no key either.
            return None, "unknown"
        state = connector.state(now or _now())
        return connector, ("ok" if state == "active" else state)

    def touch(self, connector_id: str, *, client: str | None = None, now: datetime | None = None) -> None:
        with self._db() as db:
            db.execute(
                "UPDATE connectors SET last_used_at=?, use_count=use_count+1, "
                "last_client=COALESCE(?, last_client) WHERE id=?",
                (_iso(now or _now()), _clean_client(client), connector_id),
            )

    def rotate(self, connector_id: str, now: datetime | None = None) -> tuple[catalog.Connector, str]:
        connector = self.get(connector_id)
        if connector is None:
            raise KeyError(connector_id)
        state = connector.state(now or _now())
        if state != "active":
            raise ValueError(state)
        if connector.auth == "oauth":
            raise ValueError("signed in")  # its app refreshes its own tokens; there is no link to rotate
        if connector.auth == "api":
            raise ValueError("an agent token")  # revoke it and issue a new one (G213)
        secret = secrets.token_urlsafe(32)
        with self._db() as db:
            db.execute("UPDATE connectors SET token_hash=? WHERE id=?", (_hash(secret), connector_id))
        return self.get(connector_id), f"cic_rc_{connector_id}_{secret}"

    def set_scopes(self, connector_id: str, scopes, *, widen: bool = False,
                   now: datetime | None = None) -> catalog.Connector:
        """What a live connection may do from now on: every request reads the row, so it holds from the app's next call,
        with no new sign-in. ``PermissionError`` when it would gain a permission and the caller did not say so
        (``widen``): only the person's confirmed click does. ``KeyError`` for an agent token, which is its own list."""
        wanted = [str(s) for s in (scopes or [])]
        clean = catalog.clean_scopes(wanted)
        if not clean or len(clean) != len(set(wanted)):
            raise ValueError("scopes must be a non-empty subset of " + ", ".join(catalog.SCOPES))
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM connectors WHERE id=?", (connector_id,)).fetchone()
            connector = _row(row) if row else None
            if connector is None or connector.auth == "api":
                raise KeyError(connector_id)
            if (state := connector.state(now or _now())) != "active":
                raise RuntimeError(state)
            if set(clean) - set(connector.scopes) and not widen:
                raise PermissionError(",".join(sorted(set(clean) - set(connector.scopes))))
            db.execute("UPDATE connectors SET scopes=? WHERE id=?", (",".join(sorted(clean)), connector_id))
        return self.get(connector_id)

    def revoke(self, connector_id: str, now: datetime | None = None) -> catalog.Connector:
        if self.get(connector_id) is None:
            raise KeyError(connector_id)
        with self._db() as db:
            db.execute("UPDATE connectors SET revoked_at=COALESCE(revoked_at, ?) WHERE id=?",
                       (_iso(now or _now()), connector_id))
        return self.get(connector_id)

    def revoke_approved_by(self, device_id: str, now: datetime | None = None) -> list[catalog.Connector]:
        """Ends every app the paired phone ``device_id`` let in (ruling 103) and names the ones that were still on. A
        removed phone may be a lost one, and whoever held it could have approved an app of their own."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            ids = [row["id"] for row in db.execute(
                "SELECT id FROM connectors WHERE approved_device=? AND revoked_at IS NULL", (device_id,))]
            db.executemany("UPDATE connectors SET revoked_at=? WHERE id=?", [(_iso(now or _now()), i) for i in ids])
        return [found for i in ids if (found := self.get(i)) is not None]


@dataclass(frozen=True)
class RemoteSettings:
    enabled: bool = False
    public_base_url: str | None = None


def settings_path() -> Path:
    return remote_dir() / "settings.json"


def load_settings() -> RemoteSettings:
    try:
        data = json.loads(private_store.read_text(settings_path()))
        return RemoteSettings(enabled=bool(data.get("enabled")), public_base_url=data.get("public_base_url") or None)
    except (OSError, ValueError, AttributeError):
        return RemoteSettings()


def save_settings(settings: RemoteSettings) -> None:
    path = settings_path()
    private_store.write_text(path, json.dumps(asdict(settings)))


def normalize_public_url(raw: str | None) -> str | None:
    """The person's own https address for this Mac, reduced to scheme + host
    (+ a non-443 port). Anything else — plain http, a path, credentials, a
    query — is refused: the listener serves `/mcp` and `/c/…` at the root."""
    value = (raw or "").strip()
    if not value:
        return None
    parsed = urlparse(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        raise ValueError("Use the https:// address your tunnel gave you, with nothing after the host.")
    port = f":{parsed.port}" if parsed.port and parsed.port != 443 else ""
    return f"https://{parsed.hostname}{port}"


def remote_port(env=None) -> int:
    raw = ((env if env is not None else os.environ).get("CICADA_REMOTE_PORT") or "").strip()
    try:
        port = int(raw) if raw else catalog.DEFAULT_PORT
    except ValueError:
        return catalog.DEFAULT_PORT
    return port if 0 <= port <= 65535 else catalog.DEFAULT_PORT
