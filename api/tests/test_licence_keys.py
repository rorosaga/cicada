"""G268 — offline licence keys (`scripts/release/licence.py`), unreleased: mint, verify, tamper, and the fixed
vector the Swift side (`LicenceKeyTests`) checks too, so the two sides agree on the format."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path

import pytest

RELEASE = Path(__file__).resolve().parents[2] / "scripts" / "release"
# A synthetic seed for the shared test vector; never a real signing key.
SEED = bytes([7]) * 32
VECTOR_PUBLIC = "6kpsY+KcUgq+9VB7Ey7F+ZVHdq6+vnuSQh7qaRRG0iw="
VECTOR_KEY = ("CICADA1-eyJlZCI6InBlcnNvbmFsIiwiaWF0IjoiMjAyNi0xMi0wOCIsImlkIjoidGVzdC1vcmRlci0xIiwidXBkIjoiMjAyNy0x"
              "Mi0wOCIsInYiOjF9.j-F6kltFNuU7nr7HYIZ3fGlvbCQPQkDuGWySIKhrIK8Bd_bqcBXzXJ6XrkOvZTRH7iKyvlH-BmNhGdYyAzwlAw")


def _licence():
    spec = importlib.util.spec_from_file_location("licence", RELEASE / "licence.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def lic():
    pytest.importorskip("cryptography")
    return _licence()


def _key(lic):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(SEED)


def test_mint_and_verify_round_trip(lic):
    key = _key(lic)
    text = lic.mint(key, "order-1", issued="2026-12-08", updates_until="2027-12-08")
    assert text.startswith("CICADA1-") and "=" not in text
    body = lic.verify(text, lic.raw_public(key.public_key()))
    assert body == {"v": 1, "id": "order-1", "ed": "personal", "iat": "2026-12-08", "upd": "2027-12-08"}


def test_a_key_wrapped_in_an_email_still_verifies(lic):
    key = _key(lic)
    text = lic.mint(key, "order-2", issued="2026-12-08")
    wrapped = text[:30] + "\n  " + text[30:]
    assert lic.verify(wrapped, lic.raw_public(key.public_key()))["id"] == "order-2"


def test_a_tampered_payload_or_another_key_fails(lic):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = _key(lic)
    text = lic.mint(key, "order-3", issued="2026-12-08")
    payload, sig = text[len("CICADA1-"):].split(".")
    forged = json.loads(lic.unb64url(payload)) | {"upd": "2099-01-01"}
    forged_text = "CICADA1-" + lic.b64url(json.dumps(forged, separators=(",", ":")).encode()) + "." + sig
    with pytest.raises(Exception):
        lic.verify(forged_text, lic.raw_public(key.public_key()))
    with pytest.raises(Exception):
        lic.verify(text, lic.raw_public(Ed25519PrivateKey.generate().public_key()))


def test_bad_days_are_refused(lic):
    with pytest.raises(ValueError):
        lic.mint(_key(lic), "order-4", issued="8 Dec 2026")


def test_the_shared_vector_matches_what_swift_checks(lic):
    key = _key(lic)
    assert lic.raw_public(key.public_key()) == VECTOR_PUBLIC
    minted = lic.mint(key, "test-order-1", issued="2026-12-08", updates_until="2027-12-08")
    assert minted == VECTOR_KEY, "Ed25519 is deterministic: update LicenceKeyTests.vector with this value"


def test_mint_from_env_never_prints_the_seed(lic, monkeypatch, capsys):
    monkeypatch.setenv("CICADA_LICENCE_SIGNING_KEY", base64.b64encode(SEED).decode())
    assert lic.main(["public-key"]) == 0
    assert capsys.readouterr().out.strip() == VECTOR_PUBLIC
    assert lic.main(["mint", "--id", "order-5", "--issued", "2026-12-08"]) == 0
    out = capsys.readouterr().out
    assert base64.b64encode(SEED).decode() not in out and out.startswith("CICADA1-")
