"""G132 phase 4: the device gets its own certificate for its relay-issued name by ACME TLS-ALPN-01, through the relay, so
the relay never holds one (RFC 8555, RFC 8737). Localhost only.

The end-to-end test runs Let's Encrypt's own test CA, Pebble, and its DNS stand-in, when their binaries are on hand
(``CICADA_TEST_PEBBLE_DIR``: ``pebble``, ``pebble-challtestsrv`` and Pebble's ``test/certs``); without them it is
skipped and the pure parts below still run."""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import os
import socket
import ssl
import subprocess
import time
from pathlib import Path

import pytest
from cryptography import x509

from _relay import Config, Relay
from api.remote import client_hello, relay_acme, relay_tunnel
from cicada_relay import sni

DOMAIN = "relay.test"
SECRET = b"lanterns-through-the-relay"


# ---------- the pure parts ----------


def test_the_challenge_certificate_carries_the_key_authorizations_digest():
    cert_pem, _ = relay_acme.challenge_certificate("abc.relay.test", "token.thumb")
    cert = x509.load_pem_x509_certificate(cert_pem)
    ext = cert.extensions.get_extension_for_oid(relay_acme.ACME_IDENTIFIER_OID)
    assert ext.critical is True
    assert ext.value.value == b"\x04\x20" + hashlib.sha256(b"token.thumb").digest()
    assert cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
        x509.DNSName) == ["abc.relay.test"]


def test_the_thumbprint_is_rfc7638(tmp_path):
    acme = relay_acme.Acme(tmp_path, directory="https://ca.invalid/dir", client=object())
    jwk = relay_acme._jwk(acme.account_key)
    assert list(jwk) == ["crv", "kty", "x", "y"]
    assert len(relay_acme.thumbprint(acme.account_key)) == 43
    assert oct((tmp_path / "account.key").stat().st_mode & 0o777) == "0o600"


def test_renewal_is_due_for_a_missing_wrong_or_ageing_certificate(tmp_path):
    assert relay_acme.needs_renewal(tmp_path / "none.pem", "a.relay.test")
    cert_pem, _ = relay_acme.challenge_certificate("a.relay.test", "x")      # valid for a day
    (tmp_path / "c.pem").write_bytes(cert_pem)
    assert relay_acme.needs_renewal(tmp_path / "c.pem", "a.relay.test")      # under 30 days left
    assert relay_acme.needs_renewal(tmp_path / "c.pem", "b.relay.test")      # another name
    later = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=60)
    assert relay_acme.needs_renewal(tmp_path / "c.pem", "a.relay.test", now=later) is False


def test_the_device_reads_client_hellos_exactly_as_the_relay_does():
    def hello(host, alpn):
        ctx = ssl.create_default_context()
        ctx.set_alpn_protocols(alpn)
        inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
        obj = ctx.wrap_bio(inc, out, server_hostname=host)
        with pytest.raises(ssl.SSLWantReadError):
            obj.do_handshake()
        return out.read()
    for raw in (hello("a.relay.test", ["acme-tls/1"]), hello("b.relay.test", ["h2", "http/1.1"]), b"", b"\x16\x03\x01"):
        assert client_hello.parse(raw) == (None if sni.parse(raw) is None else client_hello.Hello(
            sni.parse(raw).server_name, sni.parse(raw).alpn))
    body = lambda p: p.read_text().split('"""', 2)[2]  # noqa: E731 — the code below each module's docstring
    assert body(Path(client_hello.__file__)) == body(Path(sni.__file__))


# ---------- end to end with Pebble ----------

PEBBLE = os.environ.get("CICADA_TEST_PEBBLE_DIR", "")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _find(folder: Path, name: str) -> Path | None:
    return next((p for p in folder.rglob(name) if p.is_file()), None)


@pytest.mark.skipif(not PEBBLE, reason="set CICADA_TEST_PEBBLE_DIR to Pebble's binaries and test/certs")
def test_a_real_acme_ca_issues_the_device_its_certificate_through_the_relay(tmp_path):
    root = Path(PEBBLE)
    pebble, chall = _find(root, "pebble"), _find(root, "pebble-challtestsrv")
    api_cert, api_key, minica = _find(root, "cert.pem"), _find(root, "key.pem"), _find(root, "pebble.minica.pem")
    assert all((pebble, chall, api_cert, api_key, minica))
    tls_port, acme_port, mgmt_port, dns_port = (_free_port() for _ in range(4))
    config = {"pebble": {"listenAddress": f"127.0.0.1:{acme_port}", "managementListenAddress": f"127.0.0.1:{mgmt_port}",
                         "certificate": str(api_cert), "privateKey": str(api_key), "httpPort": _free_port(),
                         "tlsPort": tls_port, "ocspResponderURL": "", "externalAccountBindingRequired": False,
                         "keyAlgorithm": "ecdsa"}}
    (tmp_path / "pebble.json").write_text(json.dumps(config))
    env = {**os.environ, "PEBBLE_VA_NOSLEEP": "1", "PEBBLE_WFE_NONCEREJECT": "0"}
    procs = [subprocess.Popen([str(chall), "-dnsserver", f"127.0.0.1:{dns_port}", "-defaultIPv4", "127.0.0.1",
                               "-defaultIPv6", "", "-http01", "", "-https01", "", "-tlsalpn01", "", "-doh", "",
                               "-management", f"127.0.0.1:{_free_port()}"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
             subprocess.Popen([str(pebble), "-config", str(tmp_path / "pebble.json"), "-dnsserver",
                               f"127.0.0.1:{dns_port}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)]
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                socket.create_connection(("127.0.0.1", acme_port), timeout=0.2).close()
                break
            except OSError:
                assert time.monotonic() < deadline, "pebble did not start"
                time.sleep(0.1)

        async def go():
            relay = await Relay(Config(port=0, db_path=str(tmp_path / "relay.db"), passthrough_domain=DOMAIN,
                                       passthrough_port=tls_port)).start()

            async def listener(reader, writer):
                await reader.readuntil(b"\r\n\r\n")
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(SECRET)
                             + SECRET)
                await writer.drain()
                writer.close()
            plain = await asyncio.start_server(listener, "127.0.0.1", 0)
            tunnel = await relay_tunnel.Tunnel(f"ws://127.0.0.1:{relay.port}",
                                               relay_tunnel.load_key(tmp_path / "tunnel.key"),
                                               listener_port=plain.sockets[0].getsockname()[1]).start()
            try:
                host = await tunnel.wait_ready()
                acme = relay_acme.Acme(tmp_path / "acme", directory=f"https://localhost:{acme_port}/dir",
                                       verify=str(minica), serve_challenge=tunnel.serve_challenge, poll_s=0.5,
                                       timeout_s=60)
                issued = await asyncio.to_thread(acme.issue, host)
                assert tunnel.challenge is None                      # the challenge certificate is gone again
                assert oct(issued.key_file.stat().st_mode & 0o777) == "0o600"
                assert not relay_acme.needs_renewal(issued.cert_file, host)
                tunnel.set_tls(relay_tunnel.server_context(issued.cert_file, issued.key_file))

                import httpx
                roots = httpx.get(f"https://localhost:{mgmt_port}/roots/0",
                                  verify=ssl.create_default_context(cafile=str(minica))).text
                (tmp_path / "pebble-root.pem").write_text(roots)
                ctx = ssl.create_default_context(cafile=str(tmp_path / "pebble-root.pem"))
                reader, writer = await asyncio.open_connection("127.0.0.1", tls_port, ssl=ctx, server_hostname=host)
                writer.write(f"GET /mcp HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
                await writer.drain()
                assert (await asyncio.wait_for(reader.read(), 5)).endswith(SECRET)
                writer.close()
            finally:
                await tunnel.stop()
                plain.close()
                await relay.stop()
        asyncio.run(go())
    finally:
        for p in procs:
            p.terminate()
            p.wait(5)
