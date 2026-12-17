"""Read the server name (and ALPN) from a TLS ClientHello without decrypting anything (G132 phase 4).

The device's copy of the relay's parser (`relay/cicada_relay/sni.py`; the backend never imports the relay package,
`test_sync_relay_isolation`): the device peeks at the ALPN to hand Let's Encrypt's `acme-tls/1` check to the challenge
certificate. `test_relay_passthrough` keeps the two identical.

The relay routes a public TLS connection to the device whose name the client asked for, and never terminates TLS: the
only bytes it reads are the ClientHello's cleartext extensions (RFC 8446 §4.1.2, RFC 6066 §3, RFC 7301). Encrypted
ClientHello hides the inner name behind the outer one, which then names the relay's own domain: such a connection
routes nowhere and is closed.

Bounded and defensive: a hello split across several TLS records is joined up to ``MAX_HELLO`` bytes; anything that
does not parse is ``None``, never an exception.
"""
from __future__ import annotations

from dataclasses import dataclass

#: A ClientHello larger than this is not waited for (post-quantum key shares make 2–3 KB normal; 16 KB is one record).
MAX_HELLO = 16 * 1024

_HANDSHAKE = 22
_CLIENT_HELLO = 1
_EXT_SERVER_NAME = 0
_EXT_ALPN = 16


@dataclass(frozen=True)
class Hello:
    server_name: str | None
    alpn: tuple[str, ...]


def record_payload(data: bytes) -> tuple[bytes, bool] | None:
    """Join the handshake records at the start of ``data``: ``(payload so far, complete)``, or None if this is not
    TLS. ``complete`` is whether the ClientHello message is wholly present."""
    payload = bytearray()
    pos = 0
    while pos + 5 <= len(data):
        if data[pos] != _HANDSHAKE or data[pos + 1] != 3:
            return None
        length = int.from_bytes(data[pos + 3:pos + 5], "big")
        if length == 0 or length > 16384 + 2048:
            return None
        if pos + 5 + length > len(data):
            break
        payload += data[pos + 5:pos + 5 + length]
        pos += 5 + length
        if len(payload) >= 4:
            if payload[0] != _CLIENT_HELLO:
                return None
            need = 4 + int.from_bytes(payload[1:4], "big")
            if need > MAX_HELLO:
                return None
            if len(payload) >= need:
                return bytes(payload[:need]), True
    if pos == 0 and len(data) >= 5 and (data[0] != _HANDSHAKE or data[1] != 3):
        return None
    return bytes(payload), False


def parse(data: bytes) -> Hello | None:
    """The ClientHello's server name and ALPN list, from the raw bytes a client sent first; None if incomplete or not
    a ClientHello."""
    joined = record_payload(data)
    if joined is None or not joined[1]:
        return None
    msg = joined[0]
    try:
        pos = 4 + 2 + 32                                    # type+length, legacy_version, random
        sid_len = msg[pos]
        pos += 1 + sid_len
        cs_len = int.from_bytes(msg[pos:pos + 2], "big")
        pos += 2 + cs_len
        comp_len = msg[pos]
        pos += 1 + comp_len
        if pos == len(msg):
            return Hello(None, ())
        ext_total = int.from_bytes(msg[pos:pos + 2], "big")
        pos += 2
        end = pos + ext_total
        if end > len(msg):
            return None
        name: str | None = None
        alpn: list[str] = []
        while pos + 4 <= end:
            ext_type = int.from_bytes(msg[pos:pos + 2], "big")
            ext_len = int.from_bytes(msg[pos + 2:pos + 4], "big")
            body = msg[pos + 4:pos + 4 + ext_len]
            if len(body) != ext_len:
                return None
            pos += 4 + ext_len
            if ext_type == _EXT_SERVER_NAME and name is None:
                name = _server_name(body)
            elif ext_type == _EXT_ALPN:
                alpn = _alpn(body)
        return Hello(name, tuple(alpn))
    except (IndexError, ValueError):
        return None


def _server_name(body: bytes) -> str | None:
    if len(body) < 2:
        return None
    pos, end = 2, 2 + int.from_bytes(body[0:2], "big")
    while pos + 3 <= min(end, len(body)):
        kind = body[pos]
        length = int.from_bytes(body[pos + 1:pos + 3], "big")
        value = body[pos + 3:pos + 3 + length]
        pos += 3 + length
        if kind == 0 and len(value) == length:
            try:
                host = value.decode("ascii").lower().rstrip(".")
            except UnicodeDecodeError:
                return None
            if not host or len(host) > 253 or not all(c.isalnum() or c in "-." for c in host):
                return None
            return host
    return None


def _alpn(body: bytes) -> list[str]:
    out: list[str] = []
    if len(body) < 2:
        return out
    pos, end = 2, min(len(body), 2 + int.from_bytes(body[0:2], "big"))
    while pos < end:
        length = body[pos]
        value = body[pos + 1:pos + 1 + length]
        pos += 1 + length
        if len(value) == length:
            out.append(value.decode("ascii", "replace"))
    return out
