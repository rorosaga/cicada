"""G132 phase 4: the remote connector's public address at the relay, by TLS passthrough — on localhost only, nothing
deployed (owner 2026-12-01: "build the relay … tested locally, NOT deployed").

A real TLS client calls ``https://<label>.relay.test`` at the relay's public port; the relay reads only the ClientHello's
name, passes the still-encrypted bytes down the device's outbound tunnel, and the device ends TLS with its own
certificate and hands the request to its listener. The relay holds no certificate and never sees a plaintext byte."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import ssl
import struct

import pytest
from nacl.signing import SigningKey

from _relay import Config, Relay
from cicada_relay import passthrough, sni
from api.remote import relay_tunnel
from api.tests._modes import has_mode

DOMAIN = "relay.test"
SECRET = b"the-memory-says-lanterns"


def _certs(tmp_path):
    """A throwaway CA and a wildcard leaf for the test domain."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "verify test CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(1).not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "device")]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(2)
            .not_valid_before(now - dt.timedelta(minutes=1)).not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(f"*.{DOMAIN}")]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (tmp_path / "ca.pem").write_bytes(ca.public_bytes(pem))
    (tmp_path / "leaf.pem").write_bytes(leaf.public_bytes(pem))
    (tmp_path / "leaf.key").write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                          serialization.NoEncryption()))
    return tmp_path / "ca.pem", tmp_path / "leaf.pem", tmp_path / "leaf.key"


def _client_hello(host: str, alpn=("http/1.1",)) -> bytes:
    ctx = ssl.create_default_context()
    ctx.set_alpn_protocols(list(alpn))
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    obj = ctx.wrap_bio(inc, out, server_hostname=host)
    with pytest.raises(ssl.SSLWantReadError):
        obj.do_handshake()
    return out.read()


# ---------- reading the name, nothing else ----------


def test_the_name_and_alpn_come_from_a_real_client_hello():
    hello = sni.parse(_client_hello("abc.relay.test", ("acme-tls/1",)))
    assert hello == sni.Hello("abc.relay.test", ("acme-tls/1",))


def test_a_hello_split_across_records_is_joined():
    raw = _client_hello("split.relay.test")
    body = raw[5:]
    half = len(body) // 2
    records = b"".join(b"\x16\x03\x01" + struct.pack(">H", len(part)) + part for part in (body[:half], body[half:]))
    assert sni.parse(records).server_name == "split.relay.test"
    assert sni.parse(records[: len(records) - 3]) is None          # incomplete: wait for more, never guess


@pytest.mark.parametrize("data", [b"", b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", b"\x16\x03\x01\x00\x00", b"\x16\x03\x01\xff\xff" + b"\x01" * 10,
                                  b"\x17\x03\x03\x00\x05hello"])
def test_anything_else_is_no_name(data):
    assert sni.parse(data) is None


def test_the_label_is_a_dns_label_of_the_key():
    key = bytes(SigningKey.generate().verify_key)
    label = passthrough.label_for(key)
    assert len(label) == 24 and label.isalnum() and label == label.lower()
    assert passthrough.label_for(key) == label


# ---------- end to end on localhost ----------


class _Listener:
    """Stands in for the G135 listener: answers one HTTP request with the secret, in plaintext on loopback."""

    async def start(self):
        async def handle(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(SECRET) + SECRET)
            await writer.drain()
            writer.close()
        self.server = await asyncio.start_server(handle, "127.0.0.1", 0)
        return self

    @property
    def port(self):
        return self.server.sockets[0].getsockname()[1]


async def _get(port: int, host: str, cafile) -> bytes:
    ctx = ssl.create_default_context(cafile=str(cafile))
    reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=ctx, server_hostname=host)
    writer.write(f"GET /mcp HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
    await writer.drain()
    body = await asyncio.wait_for(reader.read(), 5)
    writer.close()
    return body


@pytest.fixture
def world(tmp_path):
    ca, leaf, leaf_key = _certs(tmp_path)

    async def make(**cfg):
        relay = await Relay(Config(port=0, db_path=str(tmp_path / "relay.db"), passthrough_domain=DOMAIN,
                                   passthrough_port=0, **cfg)).start()
        listener = await _Listener().start()
        tunnel = await relay_tunnel.Tunnel(f"ws://127.0.0.1:{relay.port}",
                                           relay_tunnel.load_key(tmp_path / "tunnel.key"),
                                           listener_port=listener.port,
                                           tls=relay_tunnel.server_context(leaf, leaf_key)).start()
        host = await tunnel.wait_ready()
        return relay, tunnel, host
    return make, ca, tmp_path


def test_a_client_reaches_the_device_by_name_through_the_relay(world):
    make, ca, _ = world

    async def go():
        relay, tunnel, host = await make()
        try:
            assert host.endswith("." + DOMAIN) and host.split(".")[0] == passthrough.label_for(
                bytes(tunnel.key.verify_key))
            body = await _get(relay.passthrough.port, host, ca)
            assert body.endswith(SECRET)
            assert relay.config.tls_cert == "" and relay.config.tls_key == ""   # the relay holds no certificate
        finally:
            await tunnel.stop()
            await relay.stop()
    asyncio.run(go())


def test_the_relay_carries_only_ciphertext(world, monkeypatch):
    make, ca, _ = world
    seen: list[bytes] = []
    real = passthrough._pipe

    async def tee(reader, writer, ws, idle_s):
        class R:
            async def read(self, n):
                chunk = await reader.read(n)
                seen.append(chunk)
                return chunk

        class W:
            def __getattr__(self, name):
                return getattr(ws, name)

            async def recv(self):
                msg = await ws.recv()
                if isinstance(msg, bytes):
                    seen.append(msg)
                return msg
        await real(R(), writer, W(), idle_s)
    monkeypatch.setattr(passthrough, "_pipe", tee)

    async def go():
        relay, tunnel, host = await make()
        try:
            assert (await _get(relay.passthrough.port, host, ca)).endswith(SECRET)
        finally:
            await tunnel.stop()
            await relay.stop()
    asyncio.run(go())
    carried = b"".join(seen)
    assert carried and SECRET not in carried and b"GET /mcp" not in carried


def test_a_name_with_no_device_is_closed_without_an_answer(world):
    make, ca, _ = world

    async def go():
        relay, tunnel, _host = await make()
        try:
            for name in (f"nobody00000000000000000.{DOMAIN}", "elsewhere.example", f"a.b.{DOMAIN}"):
                with pytest.raises((ssl.SSLError, ConnectionError, asyncio.IncompleteReadError, OSError)):
                    await _get(relay.passthrough.port, name, ca)
            reader, writer = await asyncio.open_connection("127.0.0.1", relay.passthrough.port)
            writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")      # not TLS at all
            assert await asyncio.wait_for(reader.read(), 5) == b""
        finally:
            await tunnel.stop()
            await relay.stop()
    asyncio.run(go())


def test_a_tunnel_must_prove_its_key(world):
    make, _ca, _ = world

    async def go():
        from websockets.asyncio.client import connect
        relay, tunnel, _host = await make()
        try:
            async with connect(f"ws://127.0.0.1:{relay.port}/v1/tunnel") as ws:
                json.loads(await ws.recv())
                other = SigningKey.generate()
                await ws.send(json.dumps({"t": "tunnel", "key": relay_tunnel._b64e(bytes(other.verify_key)),
                                          "sig": relay_tunnel._b64e(other.sign(b"not the nonce").signature)}))
                assert json.loads(await ws.recv()) == {"t": "error", "code": "bad_tunnel"}
            async with connect(f"ws://127.0.0.1:{relay.port}/v1/tunnel/stream") as ws:
                await ws.send(json.dumps({"t": "accept", "sid": "made-up"}))
                assert json.loads(await ws.recv()) == {"t": "error", "code": "unknown_stream"}
        finally:
            await tunnel.stop()
            await relay.stop()
    asyncio.run(go())


def test_without_a_domain_the_relay_serves_no_tunnel(tmp_path):
    async def go():
        from websockets.asyncio.client import connect
        from websockets.exceptions import InvalidStatus
        relay = await Relay(Config(port=0, db_path=str(tmp_path / "relay.db"))).start()
        try:
            assert not relay.passthrough.enabled and relay.passthrough._server is None
            with pytest.raises(InvalidStatus):
                async with connect(f"ws://127.0.0.1:{relay.port}/v1/tunnel"):
                    pass
        finally:
            await relay.stop()
    asyncio.run(go())


def test_the_tunnel_key_is_the_devices_own_and_private(tmp_path):
    path = tmp_path / "remote" / "tunnel.key"
    first = relay_tunnel.load_key(path)
    assert has_mode(path, 0o600)
    assert bytes(relay_tunnel.load_key(path)) == bytes(first)


def test_sockets_that_prove_nothing_are_capped(world):
    make, _ca, _ = world

    async def go():
        from websockets.asyncio.client import connect
        relay, tunnel, _host = await make(max_unauthenticated=2)
        held = []
        try:
            for _ in range(2):
                ws = await connect(f"ws://127.0.0.1:{relay.port}/v1/tunnel")
                await ws.recv()                     # the challenge: connected, unproven
                held.append(ws)
            async with connect(f"ws://127.0.0.1:{relay.port}/v1/tunnel") as ws:
                assert json.loads(await ws.recv()) == {"t": "error", "code": "busy"}
            assert relay.passthrough.unauthenticated == 2
        finally:
            for ws in held:
                await ws.close()
            await tunnel.stop()
            await relay.stop()
    asyncio.run(go())
