"""Windows Credential Manager: the keychain rail's Windows form (G187 W5).

On a Mac a credential lives in ``secrets.env`` (0600) or the Keychain. Windows keeps no mode bits, so a key file there
is only as private as its folder's ACL; the store Windows offers each account for secrets is Credential Manager
(generic credentials, sealed with the account's DPAPI key). This module is the one place that talks to it, with
``ctypes`` and no extra package.

Every Cicada credential's target is ``<namespace>/<home id>/<kind>/<name>``:

* the namespace is ``Cicada`` (the suite sets ``CICADA_CREDENTIAL_NAMESPACE`` to one of its own and deletes it at the
  end, so a test run never leaves anything behind);
* the home id is a short hash of the ``CICADA_HOME`` folder, so two homes on one account (a scratch home, a test's)
  never read each other's keys, as two ``secrets.env`` files would not.

A generic credential holds at most 2,560 bytes; a longer value is kept in parts (``<target>#1``, ``#2`` …), the count in
the first part's comment. Nothing here logs a value.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

NAMESPACE_ENV = "CICADA_CREDENTIAL_NAMESPACE"
_BLOB_MAX = 5 * 512             # CRED_MAX_CREDENTIAL_BLOB_SIZE
_TYPE_GENERIC = 1               # CRED_TYPE_GENERIC
_PERSIST_LOCAL_MACHINE = 2      # CRED_PERSIST_LOCAL_MACHINE: this account on this machine, kept across sign-ins
_ERROR_NOT_FOUND = 1168
_PARTS = "parts="


def available() -> bool:
    return os.name == "nt"


def prefix(home: Path, kind: str) -> str:
    """``<namespace>/<home id>/<kind>/``: every credential of ``kind`` for the Cicada home ``home``."""
    try:
        resolved = str(Path(home).resolve())
    except OSError:
        resolved = str(home)
    home_id = hashlib.sha256(os.path.normcase(resolved).encode("utf-8")).hexdigest()[:16]
    namespace = (os.environ.get(NAMESPACE_ENV) or "Cicada").strip() or "Cicada"
    return f"{namespace}/{home_id}/{kind}/"


# --------------------------------------------------------------------------- the API, loaded on first use

_api = None


def _load():
    global _api
    if _api is not None:
        return _api
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]

    p_cred = ctypes.POINTER(CREDENTIAL)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.CredWriteW.argtypes = [p_cred, wintypes.DWORD]
    advapi.CredWriteW.restype = wintypes.BOOL
    advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(p_cred)]
    advapi.CredReadW.restype = wintypes.BOOL
    advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    advapi.CredDeleteW.restype = wintypes.BOOL
    advapi.CredEnumerateW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                      ctypes.POINTER(ctypes.POINTER(p_cred))]
    advapi.CredEnumerateW.restype = wintypes.BOOL
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    advapi.CredFree.restype = None
    _api = (ctypes, CREDENTIAL, p_cred, advapi)
    return _api


def _fail(what: str) -> OSError:
    import ctypes

    code = ctypes.get_last_error()
    return OSError(code, f"Credential Manager could not {what} (error {code})")


def _blob(cred) -> bytes:
    ctypes = _load()[0]
    return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize) if cred.CredentialBlobSize else b""


def _read_one(target: str) -> tuple[bytes, str] | None:
    ctypes, _, p_cred, advapi = _load()
    out = p_cred()
    if not advapi.CredReadW(target, _TYPE_GENERIC, 0, ctypes.byref(out)):
        if ctypes.get_last_error() == _ERROR_NOT_FOUND:
            return None
        raise _fail("read a credential")
    try:
        return _blob(out.contents), out.contents.Comment or ""
    finally:
        advapi.CredFree(out)


def _write_one(target: str, blob: bytes, comment: str) -> None:
    ctypes, CREDENTIAL, _, advapi = _load()
    buf = (ctypes.c_ubyte * max(len(blob), 1)).from_buffer_copy(blob or b"\0")
    cred = CREDENTIAL()
    cred.Type = _TYPE_GENERIC
    cred.TargetName = target
    cred.Comment = comment
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
    cred.Persist = _PERSIST_LOCAL_MACHINE
    cred.UserName = target.rsplit("/", 1)[-1]
    if not advapi.CredWriteW(ctypes.byref(cred), 0):
        raise _fail("save a credential")


def _delete_one(target: str) -> None:
    ctypes, _, _, advapi = _load()
    if not advapi.CredDeleteW(target, _TYPE_GENERIC, 0) and ctypes.get_last_error() != _ERROR_NOT_FOUND:
        raise _fail("delete a credential")


def _parts(comment: str) -> int:
    for word in comment.split():
        if word.startswith(_PARTS) and word[len(_PARTS):].isdigit():
            return int(word[len(_PARTS):])
    return 1


# --------------------------------------------------------------------------- what callers use

def read(target: str) -> bytes | None:
    """The value kept under ``target``, or ``None``."""
    first = _read_one(target)
    if first is None:
        return None
    blob, comment = first
    chunks = [blob]
    for i in range(1, _parts(comment)):
        part = _read_one(f"{target}#{i}")
        if part is None:
            raise OSError(_ERROR_NOT_FOUND, "a credential is missing one of its parts")
        chunks.append(part[0])
    return b"".join(chunks)


def write(target: str, value: bytes) -> None:
    """Keep ``value`` under ``target``, replacing what was there."""
    old = _read_one(target)
    chunks = [value[i:i + _BLOB_MAX] for i in range(0, len(value), _BLOB_MAX)] or [b""]
    for i, chunk in enumerate(chunks[1:], start=1):
        _write_one(f"{target}#{i}", chunk, "cicada")
    _write_one(target, chunks[0], f"cicada {_PARTS}{len(chunks)}")
    for i in range(len(chunks), _parts(old[1]) if old else 1):
        _delete_one(f"{target}#{i}")


def delete(target: str) -> None:
    """Forget ``target`` and its parts. Idempotent."""
    old = _read_one(target)
    if old is None:
        return
    for i in range(1, _parts(old[1])):
        _delete_one(f"{target}#{i}")
    _delete_one(target)


def _targets(prefix_: str) -> list[str]:
    ctypes, _, p_cred, advapi = _load()
    from ctypes import wintypes

    count = wintypes.DWORD()
    found = ctypes.POINTER(p_cred)()
    if not advapi.CredEnumerateW(prefix_ + "*", 0, ctypes.byref(count), ctypes.byref(found)):
        if ctypes.get_last_error() == _ERROR_NOT_FOUND:
            return []
        raise _fail("list credentials")
    try:
        targets = [found[i].contents.TargetName or "" for i in range(count.value)]
    finally:
        advapi.CredFree(found)
    return [t for t in targets if t.startswith(prefix_)]


def names(prefix_: str) -> list[str]:
    """The names kept directly under ``prefix_`` (the part after it), parts left out."""
    return sorted(rest for rest in (t[len(prefix_):] for t in _targets(prefix_)) if "#" not in rest and "/" not in rest)


def clear(prefix_: str) -> None:
    """Delete every credential whose target starts with ``prefix_``, at any depth (the suite's cleanup)."""
    for target in _targets(prefix_):
        _delete_one(target)
