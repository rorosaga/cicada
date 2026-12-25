"""Bringing a second home in over the paired transport (G132 slice "bring-in" 4 and 5, ruling 109).

The home (A) runs it; the second home (B) only answers. Every request to B goes over the group's own path (direct, the
door, or the relay: ``sync_transport``), carrying A's own device token; B checks it against its registry
(``home_move.peer_caller``) and serves a bring-in only to the device it sealed for.

    plan:   B seals (``POST /sync/bring-in/source/seal``), sends its bundle at the frozen sha and its stores; A plans
            (read-only, no model). Anything wrong: B is told to unseal and nothing in A changed.
    apply:  A applies through its own writers (``bring_in_apply.apply``), then tells B it is done; B follows A.
    cancel: B unseals; the plan's folder is removed.
    undo:   A takes the whole merge back (``bring_in_apply.undo``), then B is a home again from its kept bank
            (``POST /sync/bring-in/source/restore``). B out of reach: A's undo stands and the restore is asked again.

One job at a time, in a backend thread (Sleep's state is per process); ``status`` is what the review sheet and the
History row read. Logs and telemetry carry ids, enums and counts only.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from loguru import logger

from api.services import osproc, private_store

SOURCE = "/sync/bring-in/source"
SOURCE_FILE = "source.json"
BUNDLE_FILE = "b.bundle"
UNDO_DAYS = 30
ASK_TIMEOUT_S = 120.0
#: A plan nobody answered (the sheet's app or this backend ended): after this the other computer's memory is opened
#: again and the plan removed.
PLAN_KEPT_S = 12 * 3600.0
#: The home keeps working while the review is open; a plan it outgrew is made again this many times, then refused.
REPLANS = 3
BUNDLE_TIMEOUT_S = 1800.0

_LOCK = threading.Lock()
_JOB: dict = {}


class RemoteRefused(Exception):
    def __init__(self, code: str, sentence: str, status: int = 409):
        super().__init__(sentence)
        self.code = code
        self.status = status


# --------------------------------------------------------------------------------------------------- the transport

def _row(a: Path, device_id: str) -> dict:
    from api.services import home_move

    r = home_move.row(home_move.registry_rows_for_door(a), device_id)
    if r is None or r.get("revoked_at"):
        raise RemoteRefused("not_paired", "That computer is not one of your devices; pair it first.", 404)
    return r


def _ask(r: dict, method: str, path: str, body: dict | None = None, *, to_file: Path | None = None,
         timeout: float = ASK_TIMEOUT_S):
    """``(status | None, body)`` from B: direct first, the relay as fallback; ``to_file`` streams a file."""
    from api.services import home_move, sync_transport

    token = home_move._own_token()   # noqa: SLF001
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"}
    if sync_transport._link() is not None and r.get("relay_ed"):   # noqa: SLF001
        status, _h, answer = sync_transport.request(r.get("address"), method, path, body=data, headers=headers,
                                                    timeout=timeout, to_file=to_file, to=r["relay_ed"])
    elif r.get("address"):
        status, _h, answer = sync_transport.direct(r["address"].rstrip("/"), method, path, body=data,
                                                   headers=headers, timeout=timeout, to_file=to_file)
    else:
        return None, None
    return status, answer


def _ok(status, answer, what: str) -> dict:
    if status is None:
        raise RemoteRefused("unreachable", f"The other computer did not answer while {what}; nothing was changed.",
                            503)
    if status == 401:
        # It no longer follows this home (it left the copy, or was paired again elsewhere): its registry does not hold
        # this computer, so nothing it has is readable here.
        raise RemoteRefused("not_following", "That computer no longer keeps a copy of this memory. Connect it again, "
                                             "then bring its memory in.")
    if status >= 300:
        detail = answer.get("detail") if isinstance(answer, dict) else None
        code = answer.get("code") if isinstance(answer, dict) else None
        raise RemoteRefused(code or "refused", detail or f"The other computer refused while {what}.", status)
    return answer if isinstance(answer, dict) else {}


# --------------------------------------------------------------------------------------------------- the job

def status() -> dict:
    with _LOCK:
        return dict(_JOB)


def _set(**changes) -> None:
    with _LOCK:
        _JOB.update(changes)


def _start(kind: str, merge_id: str | None, target) -> None:
    with _LOCK:
        if _JOB.get("running"):
            raise RemoteRefused("busy", "A bring-in is already running.")
        _JOB.clear()
        _JOB.update({"kind": kind, "mergeId": merge_id, "running": True, "startedAt": time.time()})

    def run() -> None:
        try:
            out = target()
            _set(running=False, state="done", result=out, endedAt=time.time())
        except Exception as exc:  # noqa: BLE001 - the sheet shows the sentence
            code = getattr(exc, "code", type(exc).__name__)
            logger.warning(f"bring_in remote: {kind} {merge_id or ''} stopped ({code})")
            _set(running=False, state="failed", code=code, detail=str(exc) if hasattr(exc, "code") else
                 "The bring-in stopped; nothing more was changed.", changed=getattr(exc, "changed", None),
                 endedAt=time.time())

    threading.Thread(target=run, name=f"bring-in-{kind}", daemon=True).start()


def _folder(merge_id: str) -> Path:
    from api.services import bring_in

    return bring_in.root() / merge_id


def _source(merge_id: str) -> dict | None:
    try:
        return json.loads(private_store.read_text(_folder(merge_id) / SOURCE_FILE))
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------------------------------------- plan

def plan_from_device(a: Path, device_id: str) -> dict:
    """B seals, sends its bundle and stores; A plans. Returns the review (``review``). B unsealed on any failure."""
    from api.services import bring_in, bring_in_apply

    a = Path(a)
    r = _row(a, device_id)
    _settle_earlier(a, device_id)
    merge_id = bring_in.new_merge_id()
    folder = bring_in._private_dir(_folder(merge_id))   # noqa: SLF001
    name = r.get("name") or "the other computer"
    _set(step="seal")
    sealed = _ok(*_ask(r, "POST", f"{SOURCE}/seal", {"mergeId": merge_id}), "closing its memory")
    try:
        bring_in._write_private(folder / SOURCE_FILE, {"device": device_id, "name": name, "sha": sealed.get("sha"),  # noqa: SLF001
                                                       "bankId": sealed.get("bankId"),
                                                       "follows": bool(sealed.get("follows"))})
        _set(step="bundle")
        status_, got = _ask(r, "GET", f"{SOURCE}/bundle?mergeId={merge_id}", to_file=folder / BUNDLE_FILE,
                            timeout=BUNDLE_TIMEOUT_S)
        if status_ != 200 or got is None:
            _ok(status_, got if isinstance(got, dict) else None, "sending its memory")
            raise RemoteRefused("bundle_unreadable", "The other memory arrived incomplete; nothing was changed.")
        _set(step="stores")
        stores = _ok(*_ask(r, "GET", f"{SOURCE}/stores?mergeId={merge_id}"), "sending its stores")
        _set(step="plan")
        p = bring_in.plan(a, folder / BUNDLE_FILE, bank_id=sealed.get("bankId"), expected_sha=sealed.get("sha"),
                          merge_id=merge_id, folder=folder)
        bring_in_apply.receive_stores(merge_id, stores, folder)
        private_store.unlink(folder / BUNDLE_FILE, missing_ok=True)
    except BaseException:
        _ask(r, "POST", f"{SOURCE}/finish", {"mergeId": merge_id, "outcome": "aborted"})
        osproc.rmtree(folder)
        raise
    return review(a, merge_id, p)


def plan_from_file(a: Path, file_id: str, sender: dict | None = None) -> dict:
    """The person's own other memory, opened from a file (`memory_file`): the same plan and the same review. There is no
    other computer to seal, to tell or to give back: the source row says so (``file``). ``sender`` (``{name, page}``):
    the pages are somebody else's (`from_someone`), and this is who the person says it is."""
    from api.services import bring_in, bring_in_apply, memory_file

    a = Path(a)
    merge_id = bring_in.new_merge_id()
    folder = bring_in._private_dir(_folder(merge_id))   # noqa: SLF001
    _set(step="plan")
    try:
        got = memory_file.to_bring_in(file_id, folder, sender)
        bring_in._write_private(folder / SOURCE_FILE, {"device": None, "file": True, "name": got["name"],  # noqa: SLF001
                                                       "bankId": got["bankId"], "received": got.get("received")})
        p = bring_in.plan(a, folder / "b", bank_id=got["bankId"], merge_id=merge_id, folder=folder,
                          received=bool(got.get("received")))
        bring_in_apply.receive_stores(merge_id, got["stores"], folder)
    except BaseException:
        osproc.rmtree(folder)
        raise
    return review(a, merge_id, p)


def offer(a: Path, device_id: str) -> dict:
    """Does that computer hold a memory of its own to bring in? ``{state: "ready" | "none" | "unreachable",
    conversations}``: what the pairing step and the Edit sheet ask before they offer it. Changes nothing there."""
    r = _row(Path(a), device_id)
    status_, got = _ask(r, "GET", f"{SOURCE}/offer", timeout=10.0)
    if status_ != 200 or not isinstance(got, dict):
        return {"state": "unreachable", "conversations": 0}
    n = int(got.get("conversations") or 0)
    return {"state": "ready" if n else "none", "conversations": n}


def _settle_earlier(a: Path, device_id: str) -> None:
    """Before that computer is asked again: a finished bring-in it was never told of is told now (its memory is
    already here), and a plan left unanswered is dropped. Refused when the first cannot be told."""
    from api.services import bring_in, bring_in_apply

    if not bring_in.root().is_dir():
        return
    for f in private_store.paths(bring_in.root(), "*"):
        src = _source(f.name) if bring_in.MERGE_ID_RE.match(f.name) else None
        if not src or src.get("device") != device_id:
            continue
        j = bring_in_apply.journal(f.name)
        if j is None:
            osproc.rmtree(f)
        elif j.get("state") == "done" and not src.get("token_sent"):
            if not _tell_done(a, f.name, src, _row(a, device_id)):
                raise RemoteRefused("unreachable", "That computer's memory is already here, and it was not reached to "
                                                   "be told. Try again when it is on.", 503)


def review(a: Path, merge_id: str, p: dict | None = None) -> dict:
    """What the review sheet shows (design 3): counts, the page pairs, nothing quoted from a conversation."""
    from api.services import bring_in, bring_in_apply

    f = _folder(merge_id)
    p = p or bring_in_apply._read(f / bring_in.PLAN_FILE)   # noqa: SLF001
    if p is None:
        raise RemoteRefused("no_plan", "There is no plan to bring in; plan it first.", 404)
    src = _source(merge_id) or {}
    e, pg = p["episodes"]["counts"], p["pages"]["counts"]
    b_dir = Path(p["source"].get("path") or f / "b")
    pairs = [{"b": row["b"], "a": pr["a"], "ticked": bool(pr.get("ticked")), "why": pr.get("why"),
              "type": row.get("type"), "bName": _name(b_dir, row["b"]), "aName": _name(a, pr["a"])}
             for row in p["pages"]["rows"] if row.get("class") in (bring_in.SAME, bring_in.MAYBE)
             for pr in row.get("pairs") or ()]
    pairs.sort(key=lambda x: (not x["ticked"], x["bName"].lower()))
    new_types: dict[str, int] = {}
    for row in p["pages"]["rows"]:
        if row.get("class") == "new":
            new_types[row.get("type") or "page"] = new_types.get(row.get("type") or "page", 0) + 1
    inv = p.get("inventory") or {}
    return {
        "mergeId": merge_id, "name": src.get("name") or "the other computer", "device": src.get("device"),
        "file": bool(src.get("file")), "received": _received(a, b_dir, merge_id, src, pairs),
        "conversations": {"new": e["new"], "already": e["already"] + e["continues"], "otherVersions": e["diverged"]},
        "pairs": pairs, "newPages": new_types,
        # What comes beside the pages (`bring_in_choices`), and what stays on B: the sheet says both, so the person
        # never believes a thing came that did not.
        "carried": inv.get("choices") or {}, "notCarried": inv.get("left") or {},
        "deletes": {"deletedHere": e["deleted_here"],
                    "deletedThereStillHere": len(p["episodes"]["deletedOnBStillHere"])},
        "sleepReads": p["episodes"]["sleepReads"],
        "journal": _journal_view(bring_in_apply.journal(merge_id)),
    }


def _received(a: Path, b: Path, merge_id: str, src: dict, pairs: list[dict]) -> dict | None:
    """Somebody else's pages: who from, and what an earlier file of the same pages brought. Each pair gets the first
    words of both pages, for *Compare*."""
    r = src.get("received")
    if not r:
        return None
    for p in pairs:
        p["aSays"], p["bSays"] = _says(a, p["a"]), _says(b, p["b"], summary=False)      # theirs only says who sent it
    earlier = next((row for row in history_rows(1000) if row["state"] == "done" and row["mergeId"] != merge_id
                    and _same_pages(r, (_source(row["mergeId"]) or {}).get("received")) and (row["undoUntil"] or 0) > time.time()), None)
    return {"from": r["from"], "title": r["title"], "made": r["made"],
            "earlier": {"mergeId": earlier["mergeId"], "at": earlier["at"]} if earlier else None}


def _says(bank: Path, page_id: str, *, summary: bool = True) -> list[str]:
    """What a page says, in a few lines: its first paragraphs, then its newest facts."""
    from api.services import markdown_parser, section_provenance
    from api.services.claim_reads import page_claims
    from api.services.claims import is_current

    path = bank / "entities" / f"{page_id}.md"
    try:
        scanned = section_provenance.scan(markdown_parser.parse(path, ledger=False).body)
        facts = sorted((c for c in page_claims(path) or [] if is_current(c)), key=lambda c: str(c.valid_from or ""),
                       reverse=True)
    except Exception:  # noqa: BLE001 - a page that can't be read is only its name
        return []
    lines = [i.text for s in ("summary",) * summary + ("article", "key_facts") for i in scanned.get(s, ())][:3] + [c.text for c in facts]
    return [" ".join(x.split())[:240] for x in lines[:6]]


_NAME = re.compile(r"^name:\s*(.+?)\s*$", re.M)


def _name(bank: Path, page_id: str) -> str:
    """A page's name from its front matter (the first 2 KB), else its id."""
    try:
        with private_store.open_text(bank / "entities" / f"{page_id}.md", errors="replace") as fh:
            m = _NAME.search(fh.read(2048).split("\n---", 1)[0])
    except OSError:
        return page_id
    return m.group(1).strip("'\"") if m else page_id


def _journal_view(j: dict | None) -> dict | None:
    if not j:
        return None
    started = j.get("startedAt") or 0
    view = {"state": j.get("state"), "steps": [s for s, v in (j.get("steps") or {}).items() if (v or {}).get("done")],
            "finishedAt": j.get("finishedAt"), "sourceRestored": j.get("sourceRestored")}
    if j.get("state") == "done" and j.get("finishedAt"):
        view["undoUntil"] = j["finishedAt"] + UNDO_DAYS * 86400
    view["startedAt"] = started
    return view


# --------------------------------------------------------------------------------------------------- apply, cancel

def apply_remote(a: Path, merge_id: str, ticks: dict[str, str | None] | None = None, replace: str | None = None) -> dict:
    """A applies; then B is told it is done and follows A (a device token minted for it here)."""
    from api.services import bring_in_apply, device_tokens

    a = Path(a)
    src = _source(merge_id)
    if src is None:
        raise RemoteRefused("no_plan", "There is no plan to bring in; plan it first.", 404)
    if src.get("file"):
        _set(step="apply")
        if replace:
            _replaces(merge_id, src, replace)
            bring_in_apply.undo(a, replace)          # refused whole when the person changed a page it brought
        return {"state": _apply_fresh(a, merge_id, src, ticks).get("state"), "followed": None}
    r = _row(a, src["device"])
    _set(step="apply")
    try:
        j = _apply_fresh(a, merge_id, src, ticks)
    except Exception:
        _tell_aborted(merge_id, src, r)
        raise
    _set(step="follow")
    followed = _tell_done(a, merge_id, src, r)
    return {"state": j.get("state"), "followed": followed}


def _same_pages(r: dict, was: dict | None) -> bool:
    """The same pages from the same person. The file's own word for "the same pages" is not enough: a stranger's file can
    copy it, and would then offer to take out what somebody else sent."""
    def who(x: dict) -> tuple:
        return x.get("share"), x.get("page") or x.get("from")

    return bool(was and r.get("share")) and who(r) == who(was)


def _replaces(merge_id: str, src: dict, earlier: str) -> None:
    """A newer file takes the place only of an earlier one of the same pages."""
    r, was = src.get("received") or {}, (_source(earlier) or {}).get("received") or {}
    if earlier == merge_id or not _same_pages(r, was):
        raise RemoteRefused("not_the_same", "That isn't an earlier copy of these pages.")


def _apply_fresh(a: Path, merge_id: str, src: dict, ticks: dict[str, str | None] | None) -> dict:
    """Apply; when this memory moved on while the person read the review (a conversation captured, a question
    answered), plan again from the same frozen source and apply that. The person's ticks stay: a pair they never saw
    is never joined, one that is gone is dropped."""
    from api.services import bring_in, bring_in_apply

    f = _folder(merge_id)
    for left in range(REPLANS, -1, -1):
        try:
            return bring_in_apply.apply(a, merge_id, folder=f, ticks=ticks, name=src.get("name"))
        except bring_in_apply.ApplyRefused as exc:
            if exc.code != "stale_plan" or not left:
                raise
        seen = bring_in_apply._read(f / bring_in.PLAN_FILE) or {}   # noqa: SLF001
        ticks = {**{row["b"]: row.get("join_into") for row in seen["pages"]["rows"]}, **(ticks or {})}
        p = bring_in.plan(a, f / "b", bank_id=seen["source"]["bankId"], expected_sha=seen["source"]["head"],
                          merge_id=merge_id, folder=f, received=bool(seen.get("received")))
        offered = {(row["b"], pr["a"]) for row in p["pages"]["rows"] for pr in row.get("pairs") or ()}
        ticks = {row["b"]: (ticks.get(row["b"]) if (row["b"], ticks.get(row["b"])) in offered else None)
                 for row in p["pages"]["rows"] if row.get("b")}
    raise AssertionError("unreachable")


def _tell_aborted(merge_id: str, src: dict, r: dict) -> bool:
    from api.services import bring_in

    status_, _answer = _ask(r, "POST", f"{SOURCE}/finish", {"mergeId": merge_id, "outcome": "aborted"})
    # A 404: it holds no seal for this bring-in any more, which is what was asked.
    if status_ is None or (status_ >= 300 and status_ != 404):
        return False
    src["aborted_told"] = True
    bring_in._write_private(_folder(merge_id) / SOURCE_FILE, src)   # noqa: SLF001
    return True


def _tell_done(a: Path, merge_id: str, src: dict, r: dict) -> bool:
    """B is told the bring-in is done (once): it follows A, with a token minted here if it was a home until now. B
    out of reach stays sealed, admitting nothing, and is told again by :func:`retry_pending`."""
    from api.services import bring_in, device_tokens

    if src.get("token_sent"):
        return True
    device = None
    token = None
    if not src.get("follows"):      # a home until now: it follows this one from here, with its own token
        device, token = device_tokens.store().create(src.get("name") or "Second computer")
    status_, _answer = _ask(r, "POST", f"{SOURCE}/finish", {"mergeId": merge_id, "outcome": "done", "token": token})
    if status_ is None or status_ >= 300:
        if device is not None:
            device_tokens.store().revoke(device.id)      # never left behind: the next try mints its own
        logger.warning(f"bring_in remote: {merge_id} applied; the other computer was not reached to follow")
        return False
    src["token_sent"] = True
    bring_in._write_private(_folder(merge_id) / SOURCE_FILE, src)   # noqa: SLF001
    return True


def retry_pending(a: Path) -> int:
    """Every minute while this computer is the home (``home_move``'s peer watch): a computer that was out of reach is
    told that its memory was brought in, or that the bring-in was undone. Returns how many were told."""
    from api.services import bring_in, bring_in_apply

    if status().get("running") or not bring_in.root().is_dir():
        return 0
    told = 0
    for f in private_store.paths(bring_in.root(), "*"):
        src = _source(f.name) if bring_in.MERGE_ID_RE.match(f.name) else None
        if not src:
            continue
        j = bring_in_apply.journal(f.name)
        if src.get("file"):
            if j is None and time.time() - f.stat().st_mtime > PLAN_KEPT_S:
                osproc.rmtree(f)
            continue
        try:
            if j is None:
                if time.time() - f.stat().st_mtime > PLAN_KEPT_S:
                    told += _tell_aborted(f.name, src, _row(Path(a), src["device"]))
                    osproc.rmtree(f)
                continue
            if j.get("state") == "aborted" and not src.get("aborted_told"):
                told += _tell_aborted(f.name, src, _row(Path(a), src["device"]))
                continue
            if j.get("state") == "done" and not src.get("token_sent"):
                told += _tell_done(Path(a), f.name, src, _row(Path(a), src["device"]))
            elif j.get("state") == "undone" and j.get("sourceRestored") is False:
                told += bool(retry_restore(Path(a), f.name)["sourceRestored"])
        except RemoteRefused:
            continue
    return told


def cancel(a: Path, merge_id: str) -> dict:
    from api.services import bring_in_apply

    j = bring_in_apply.journal(merge_id)
    if j is not None and j.get("state") not in ("aborted",):
        raise RemoteRefused("started", "This bring-in already began; undo it instead.")
    src = _source(merge_id)
    if src is not None and not src.get("file"):
        try:
            _ask(_row(Path(a), src["device"]), "POST", f"{SOURCE}/finish", {"mergeId": merge_id,
                                                                           "outcome": "aborted"})
        except RemoteRefused:
            pass
    osproc.rmtree(_folder(merge_id))
    return {"cancelled": True}


# --------------------------------------------------------------------------------------------------- undo (slice 5)

def undo_remote(a: Path, merge_id: str) -> dict:
    """The whole merge taken back on A, then B a home again from its kept bank. A refused undo names the pages that
    changed since (``changed``); B out of reach leaves A undone and the restore to ask again (``retry_restore``)."""
    from api.services import bring_in_apply

    a = Path(a)
    j = bring_in_apply.journal(merge_id)
    if j is None:
        raise RemoteRefused("not_done", "There is no finished bring-in to undo.", 404)
    if j.get("state") == "done":
        if j.get("finishedAt") and time.time() > j["finishedAt"] + UNDO_DAYS * 86400:
            raise RemoteRefused("too_late", f"A bring-in can be undone for {UNDO_DAYS} days; each join can still be "
                                            "undone from its page.")
        _set(step="undo")
        j = bring_in_apply.undo(a, merge_id)
    return retry_restore(a, merge_id)


def retry_restore(a: Path, merge_id: str) -> dict:
    from api.services import bring_in_apply

    j = bring_in_apply.journal(merge_id) or {}
    if j.get("state") != "undone":
        raise RemoteRefused("not_undone", "The bring-in was not undone here.")
    src = _source(merge_id) or {}
    if src.get("file"):
        return {"state": "undone", "sourceRestored": None}
    restored = False
    if src.get("device"):
        _set(step="restore")
        try:
            status_, _answer = _ask(_row(a, src["device"]), "POST", f"{SOURCE}/restore", {"mergeId": merge_id})
            restored = status_ is not None and status_ < 300
        except RemoteRefused:
            restored = False
    j["sourceRestored"] = restored
    bring_in_apply._save(Path(j["folder"]), j)   # noqa: SLF001
    return {"state": "undone", "sourceRestored": restored}


def history_rows(limit: int = 20) -> list[dict]:
    """The Sleep page's History rows: one per bring-in that finished, with its Undo while it lasts."""
    from api.services import bring_in, bring_in_apply

    root = bring_in.root()
    if not root.is_dir():
        return []
    rows = []
    for f in private_store.paths(root, "*"):
        j = bring_in_apply.journal(f.name, f) if f.is_dir() else None
        if not j or j.get("state") not in ("done", "undone"):
            continue
        view = _journal_view(j) or {}
        rows.append({"mergeId": f.name, "name": j.get("name") or "the other computer", "state": j["state"],
                     "at": j.get("finishedAt"), "undoUntil": view.get("undoUntil") if j["state"] == "done" else None,
                     "sourceRestored": j.get("sourceRestored"), "file": bool((_source(f.name) or {}).get("file")),
                     "received": bool((_source(f.name) or {}).get("received"))})
    rows.sort(key=lambda x: x.get("at") or 0, reverse=True)
    return rows[:limit]


def start(kind: str, a: Path, *, device: str | None = None, merge_id: str | None = None, ticks=None,
          file_id: str | None = None, sender: dict | None = None, replace: str | None = None) -> dict:
    if kind == "plan" and file_id:
        _start(kind, None, lambda: plan_from_file(a, file_id, sender))
    elif kind == "plan":
        _start(kind, None, lambda: plan_from_device(a, device or ""))
    elif kind == "apply":
        _start(kind, merge_id, lambda: apply_remote(a, merge_id or "", ticks, replace))
    elif kind == "undo":
        _start(kind, merge_id, lambda: undo_remote(a, merge_id or ""))
    else:
        raise RemoteRefused("unknown", "No such step.", 404)
    return status()
