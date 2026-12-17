"""A test client whose paired phones hold a key and sign with it, as the phone app does since 2026-10-29. Ruling 111b
(2026-12-10): a phone token not tied to a key only sends, so a test about what a phone reads or changes needs one."""
from __future__ import annotations

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from api.services import device_proof


class PhoneClient(TestClient):
    """``POST /pair`` carries a new key's proof, and every request with that token its own. Any other request, and one
    that already has a ``DPoP`` header, goes out as written."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.keys: dict[str, ec.EllipticCurvePrivateKey] = {}

    def send(self, request, **kwargs):
        token = request.headers.get("authorization", "").partition(" ")[2]
        pairing = request.method == "POST" and request.url.path == "/pair"
        key = ec.generate_private_key(ec.SECP256R1()) if pairing else self.keys.get(token)
        if key is not None and device_proof.HEADER not in request.headers:
            request.headers[device_proof.HEADER] = device_proof.make_proof(
                key, request.method, str(request.url.copy_with(query=None)), token=None if pairing else token)
        response = super().send(request, **kwargs)
        if pairing and response.status_code == 409 and key is not None:
            # A computer's code: its token is tied to no key, and the refusal left the code waiting.
            del request.headers[device_proof.HEADER]
            return super().send(request, **kwargs)
        if pairing and response.status_code == 201:
            self.keys[response.json()["token"]] = key
        return response
