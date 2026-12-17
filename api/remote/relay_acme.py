"""The device's own certificate for its relay-issued name, by ACME TLS-ALPN-01 through the relay (G132 phase 4).

Under TLS passthrough the relay must never hold a certificate, so the device gets one itself: it asks the CA (Let's
Encrypt in production) for ``<label>.<domain>``, and the CA proves the device controls that name by connecting to it on
port 443 with ALPN ``acme-tls/1`` — which reaches this device through the relay like any other client (RFC 8737). The
device answers that one connection with a self-signed challenge certificate carrying the key authorization's digest.

A minimal RFC 8555 client: one account key (P-256, 0600, outside every bank), one order per name, the certificate and
its key written 0600 beside it. No third-party ACME library; ``cryptography`` and ``httpx`` only. Nothing here runs
unless the person turned the relay address on.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import ssl
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID, ObjectIdentifier

ACME_TLS_ALPN = "acme-tls/1"
#: id-pe-acmeIdentifier (RFC 8737 §3).
ACME_IDENTIFIER_OID = ObjectIdentifier("1.3.6.1.5.5.7.1.31")
LETS_ENCRYPT = "https://acme-v02.api.letsencrypt.org/directory"
#: Renew when less than this is left (Let's Encrypt's own guidance is a third of the lifetime).
RENEW_BEFORE = dt.timedelta(days=30)


class AcmeError(Exception):
    """A step the CA refused, with its problem type only (never the account URL or a token)."""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _write_private(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def _load_or_make_key(path: Path) -> ec.EllipticCurvePrivateKey:
    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), None)
    key = ec.generate_private_key(ec.SECP256R1())
    _write_private(path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return key


def _jwk(key: ec.EllipticCurvePrivateKey) -> dict:
    nums = key.public_key().public_numbers()
    return {"crv": "P-256", "kty": "EC", "x": _b64(nums.x.to_bytes(32, "big")), "y": _b64(nums.y.to_bytes(32, "big"))}


def thumbprint(key: ec.EllipticCurvePrivateKey) -> str:
    """RFC 7638: the JWK's required members, sorted, no whitespace."""
    return _b64(hashlib.sha256(json.dumps(_jwk(key), sort_keys=True, separators=(",", ":")).encode()).digest())


def challenge_certificate(host: str, key_authorization: str) -> tuple[bytes, bytes]:
    """RFC 8737 §3: a self-signed certificate for ``host`` whose critical acmeIdentifier extension is the SHA-256 of
    the key authorization. ``(cert PEM, key PEM)``; used for the CA's one validation connection, then dropped."""
    key = ec.generate_private_key(ec.SECP256R1())
    digest = hashlib.sha256(key_authorization.encode()).digest()
    now = dt.datetime.now(dt.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            # DER OCTET STRING of the digest: 0x04, length 32, the bytes.
            .add_extension(x509.UnrecognizedExtension(ACME_IDENTIFIER_OID, b"\x04\x20" + digest), critical=True)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    return cert.public_bytes(pem), key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                     serialization.NoEncryption())


def challenge_context(cert_pem: bytes, key_pem: bytes, folder: Path) -> ssl.SSLContext:
    """A server context that answers only ``acme-tls/1`` with the challenge certificate."""
    cert_file, key_file = folder / "challenge.pem", folder / "challenge.key"
    _write_private(cert_file, cert_pem)
    _write_private(key_file, key_pem)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert_file), str(key_file))
    ctx.set_alpn_protocols([ACME_TLS_ALPN])
    for path in (cert_file, key_file):
        path.unlink(missing_ok=True)
    return ctx


def needs_renewal(cert_file: Path, host: str, now: dt.datetime | None = None) -> bool:
    if not cert_file.exists():
        return True
    try:
        cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
            x509.DNSName)
    except Exception:  # noqa: BLE001 — an unreadable certificate is renewed, never trusted
        return True
    now = now or dt.datetime.now(dt.timezone.utc)
    return host not in names or cert.not_valid_after_utc - now < RENEW_BEFORE


@dataclass
class Issued:
    cert_file: Path
    key_file: Path


class Acme:
    """One account, ``issue(host)`` for one name. ``serve_challenge(ctx | None)`` is how the tunnel is told to answer
    ``acme-tls/1`` connections with the challenge certificate, and to stop."""

    def __init__(self, folder: Path, *, directory: str = LETS_ENCRYPT, verify: str | bool = True,
                 serve_challenge=None, poll_s: float = 2.0, timeout_s: float = 120.0, client=None):
        import httpx

        self.folder = folder
        self.directory_url = directory
        self.serve_challenge = serve_challenge
        self.poll_s = poll_s
        self.timeout_s = timeout_s
        if isinstance(verify, str):
            verify = ssl.create_default_context(cafile=verify)
        self.http = client or httpx.Client(verify=verify, timeout=15, follow_redirects=False, trust_env=False,
                                           headers={"User-Agent": "cicada-relay-acme"})
        self.account_key = _load_or_make_key(folder / "account.key")
        self.kid: str | None = None
        self._dir: dict | None = None
        self._nonce: str | None = None

    # -- JWS ----------------------------------------------------------------------------------------------------
    def _directory(self) -> dict:
        if self._dir is None:
            resp = self.http.get(self.directory_url)
            resp.raise_for_status()
            self._dir = resp.json()
        return self._dir

    def _new_nonce(self) -> str:
        if self._nonce:
            nonce, self._nonce = self._nonce, None
            return nonce
        resp = self.http.head(self._directory()["newNonce"])
        return resp.headers["Replay-Nonce"]

    def _post(self, url: str, payload, *, retry: bool = True):
        protected = {"alg": "ES256", "nonce": self._new_nonce(), "url": url}
        if self.kid:
            protected["kid"] = self.kid
        else:
            protected["jwk"] = _jwk(self.account_key)
        body64 = "" if payload is None else _b64(json.dumps(payload).encode())
        prot64 = _b64(json.dumps(protected).encode())
        der = self.account_key.sign(f"{prot64}.{body64}".encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        sig = _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        resp = self.http.post(url, content=json.dumps({"protected": prot64, "payload": body64, "signature": sig}),
                              headers={"Content-Type": "application/jose+json"})
        self._nonce = resp.headers.get("Replay-Nonce")
        if resp.status_code >= 400:
            problem = _problem(resp)
            if retry and problem.endswith(":badNonce"):
                return self._post(url, payload, retry=False)
            raise AcmeError(problem)
        return resp

    def _account(self):
        if self.kid:
            return
        resp = self._post(self._directory()["newAccount"], {"termsOfServiceAgreed": True})
        self.kid = resp.headers["Location"]

    def _poll(self, url: str, until: tuple[str, ...]) -> dict:
        deadline = time.monotonic() + self.timeout_s
        while True:
            body = self._post(url, None).json()
            if body.get("status") in until:
                return body
            if body.get("status") == "invalid":
                raise AcmeError("invalid:" + str((body.get("error") or {}).get("type", "")).rsplit(":", 1)[-1])
            if time.monotonic() > deadline:
                raise AcmeError("timeout")
            time.sleep(self.poll_s)

    # -- issuance -----------------------------------------------------------------------------------------------
    def issue(self, host: str) -> Issued:
        self._account()
        order_resp = self._post(self._directory()["newOrder"], {"identifiers": [{"type": "dns", "value": host}]})
        order_url, order = order_resp.headers["Location"], order_resp.json()
        for authz_url in order["authorizations"]:
            authz = self._post(authz_url, None).json()
            if authz.get("status") == "valid":
                continue
            chall = next((c for c in authz.get("challenges", []) if c.get("type") == "tls-alpn-01"), None)
            if chall is None:
                raise AcmeError("no_tls_alpn_challenge")
            key_auth = f"{chall['token']}.{thumbprint(self.account_key)}"
            cert_pem, key_pem = challenge_certificate(host, key_auth)
            if self.serve_challenge:
                self.serve_challenge(challenge_context(cert_pem, key_pem, self.folder))
            try:
                self._post(chall["url"], {})
                self._poll(authz_url, ("valid",))
            finally:
                if self.serve_challenge:
                    self.serve_challenge(None)
        leaf_key = ec.generate_private_key(ec.SECP256R1())
        csr = (x509.CertificateSigningRequestBuilder()
               .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
               .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
               .sign(leaf_key, hashes.SHA256()))
        order = self._poll(order_url, ("ready", "valid"))
        if order["status"] == "ready":
            self._post(order["finalize"], {"csr": _b64(csr.public_bytes(serialization.Encoding.DER))})
            order = self._poll(order_url, ("valid",))
        chain = self._post(order["certificate"], None).content
        issued = Issued(self.folder / "relay-cert.pem", self.folder / "relay-cert.key")
        _write_private(issued.key_file, leaf_key.private_bytes(serialization.Encoding.PEM,
                                                               serialization.PrivateFormat.PKCS8,
                                                               serialization.NoEncryption()))
        _write_private(issued.cert_file, chain)
        return issued


def _problem(resp) -> str:
    try:
        kind = str(resp.json().get("type", ""))
    except ValueError:
        kind = ""
    return kind or f"http_{resp.status_code}"
