#!/usr/bin/env python3
"""Offline licence keys for Cicada (G268). Unreleased: no build carries a licence public key yet.

A key is `CICADA1-<payload>.<signature>`, both base64url without padding. The payload is compact JSON,
{"v":1,"id":"<order id>","ed":"<edition>","iat":"yyyy-MM-dd","upd":"yyyy-MM-dd"}, `upd` optional (the last day of
updates the key covers). The signature is Ed25519 over the payload's exact bytes. The app checks it on the Mac with
the public key `bundle.sh` stamps into Info.plist (`CicadaLicencePublicKey`), like the updater's key.

The private key lives only in the owner's macOS login keychain (generic password, service "Cicada licence signing",
account "cicada"), made on his Mac with `keygen`. This script never prints it and never writes it to a file.

    licence.py keygen                      # make the key pair in the keychain; refuses if one is there
    licence.py public-key                  # base64 raw public key -> scripts/release/licence-public-key.txt
    licence.py mint --id ORDER [--edition personal] [--updates-until yyyy-MM-dd] [--issued yyyy-MM-dd]
    licence.py verify KEY                  # checks KEY against scripts/release/licence-public-key.txt

A server that mints keys after a sale reads the private key from $CICADA_LICENCE_SIGNING_KEY (base64 of the raw
32-byte seed) instead of the keychain; `mint` uses it too when it is set. Needs `cryptography`
(`uv run --with cryptography scripts/release/licence.py ...`).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

PREFIX = "CICADA1-"
SERVICE = "Cicada licence signing"
ACCOUNT = "cicada"
PUBLIC_KEY_FILE = Path(__file__).resolve().parent / "licence-public-key.txt"
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64url(text: str) -> bytes:
    if "=" in text:
        raise ValueError("padded")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def raw_public(key: Ed25519PublicKey) -> str:
    return base64.b64encode(key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def seed_bytes(key: Ed25519PrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                             serialization.NoEncryption())


def _keychain_seed() -> str | None:
    out = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                         capture_output=True, text=True, encoding="utf-8")
    return out.stdout.strip() or None if out.returncode == 0 else None


def private_key() -> Ed25519PrivateKey:
    seed = os.environ.get("CICADA_LICENCE_SIGNING_KEY", "").strip() or _keychain_seed()
    if not seed:
        sys.exit("no licence signing key: run `licence.py keygen` on the owner's Mac first")
    raw = base64.b64decode(seed)
    if len(raw) != 32:
        sys.exit("the licence signing key is not a 32-byte Ed25519 seed")
    return Ed25519PrivateKey.from_private_bytes(raw)


def mint(key: Ed25519PrivateKey, order_id: str, edition: str = "personal", issued: str | None = None,
         updates_until: str | None = None) -> str:
    issued = issued or dt.date.today().isoformat()
    for day in filter(None, (issued, updates_until)):
        if not DAY.match(day):
            raise ValueError(f"not a yyyy-MM-dd day: {day}")
    if not order_id:
        raise ValueError("an order id is required")
    body = {"v": 1, "id": order_id, "ed": edition, "iat": issued}
    if updates_until:
        body["upd"] = updates_until
    payload = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
    return f"{PREFIX}{b64url(payload)}.{b64url(key.sign(payload))}"


def verify(text: str, public_b64: str) -> dict:
    text = "".join(text.split())
    if not text.startswith(PREFIX):
        raise ValueError("malformed")
    payload_b64, _, sig_b64 = text[len(PREFIX):].partition(".")
    payload, sig = unb64url(payload_b64), unb64url(sig_b64)
    Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64)).verify(sig, payload)
    return json.loads(payload)


def keygen() -> int:
    if _keychain_seed():
        sys.exit(f'a key is already in the keychain ("{SERVICE}"); delete it in Keychain Access first if you mean to')
    seed = base64.b64encode(seed_bytes(Ed25519PrivateKey.generate())).decode()
    # `security -i` reads the command from stdin, so the seed never appears in a process list.
    cmd = f'add-generic-password -s "{SERVICE}" -a "{ACCOUNT}" -w "{seed}" -T ""\n'
    done = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0 or not _keychain_seed():
        sys.exit("could not store the key in the keychain")
    print(f'stored in the login keychain as "{SERVICE}". Next: licence.py public-key > {PUBLIC_KEY_FILE.name}')
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    sub.add_parser("public-key")
    m = sub.add_parser("mint")
    m.add_argument("--id", required=True)
    m.add_argument("--edition", default="personal")
    m.add_argument("--issued")
    m.add_argument("--updates-until")
    v = sub.add_parser("verify")
    v.add_argument("key")
    a = p.parse_args(argv)
    if a.cmd == "keygen":
        return keygen()
    if a.cmd == "public-key":
        print(raw_public(private_key().public_key()))
        return 0
    if a.cmd == "mint":
        print(mint(private_key(), a.id, a.edition, a.issued, a.updates_until))
        return 0
    try:
        print(json.dumps(verify(a.key, PUBLIC_KEY_FILE.read_text().strip())))
    except Exception:
        print("key does NOT verify", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
