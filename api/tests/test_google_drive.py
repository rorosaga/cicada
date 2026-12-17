"""Google Docs through Drive as a source (G155): a third consent on the Google sign-in, and the reader.

Hermetic: a fake Google and a fake Drive API; every name, title and text is invented (``example.test``).
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest

from api.tests import _clock
from api.services import markdown_parser
from api.services.connections import secrets
from api.services.connectors import ADAPTERS, base, google_auth, google_drive, tier2
from test_google_calendar import ME, FakeGoogle, _signed_in, bank  # noqa: F401  (the fixture and the shared fakes)

pytestmark = pytest.mark.usefixtures("pinned_clock")

NOW = _clock.PINNED_NOW.replace(microsecond=0)


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def doc(fid, name="Project notes", *, modified=2, mine_edit=None, owned=True, editor="me", mime=google_drive.DOC_MIME,
        trashed=False):
    last = ({"displayName": "Me Example", "me": True} if editor == "me"
            else {"displayName": "Ana Example", "me": False} if editor else None)
    out = {"id": fid, "name": name, "mimeType": mime, "trashed": trashed, "modifiedTime": ago(modified),
           "createdTime": ago(30), "ownedByMe": owned, "webViewLink": f"https://docs.google.com/document/d/{fid}/edit",
           "owners": [{"displayName": "Me Example", "me": owned}]}
    if mine_edit is not None:
        out["modifiedByMeTime"] = ago(mine_edit)
    if last:
        out["lastModifyingUser"] = last
    return out


class FakeDrive:
    """The Drive API: ``files`` is ``{id: (metadata, text)}``; ``changes`` the next change list."""

    def __init__(self, files):
        self.files = files
        self.changes: list[dict] = []
        self.requests: list[tuple] = []
        self.token = 100

    def paths(self):
        return [r[1].removeprefix(google_drive.API_BASE) for r in self.requests]

    async def __call__(self, method, url, *, headers, params=None, json=None):
        self.requests.append((method, url, params, headers))
        assert method == "GET" and url.startswith(google_drive.API_BASE + "/drive/v3/"), (method, url)
        assert "alt" not in (params or {}), "a file's bytes are never asked for"
        path = url.removeprefix(google_drive.API_BASE + "/drive/v3/")
        p = params or {}
        if path == "changes/startPageToken":
            return tier2.Response(200, {"startPageToken": str(self.token)})
        if path == "files":
            assert "application/vnd.google-apps.document" in p["q"] and "'me' in owners" in p["q"]
            return tier2.Response(200, {"files": [{"id": f} for f in self.files]})
        if path == "changes":
            self.token += 1
            return tier2.Response(200, {"changes": self.changes, "newStartPageToken": str(self.token)})
        if path.endswith("/export"):
            assert p["mimeType"] == "text/plain"
            fid = path.split("/")[1]
            return tier2.Response(200, self.files[fid][1], {"content-type": "text/plain"})
        fid = path.split("/")[1]
        if fid not in self.files:
            return tier2.Response(404, {"error": {"code": 404}})
        return tier2.Response(200, self.files[fid][0])


def _run(bank, server, **kw):
    return asyncio.run(google_drive.sync(bank, http_fn=server, **kw))


def _stored(bank):
    out = {}
    for path in (bank / "episodes").glob("*.md"):
        parsed = markdown_parser.parse(path)
        sid = str(parsed.frontmatter.get("source_id") or "")
        if sid.startswith("google-drive:"):
            out[sid] = parsed
    return out


def _live(bank):
    return {s: p for s, p in _stored(bank).items() if not p.frontmatter.get("source_deleted_at")}


def sid(fid):
    return f"google-drive:{fid}"


def _lines(parsed):
    return [ln for ln in parsed.body.splitlines() if ln.startswith(("user:", "assistant:", "speaker:"))]


# --- the consent ----------------------------------------------------------------------------------------------------


def test_the_third_row_is_one_more_incremental_consent(bank, monkeypatch):
    from urllib.parse import parse_qs, urlparse

    _signed_in(services=("gmail", "calendar"))
    url = google_drive.authorize_url("d1", base_url="http://127.0.0.1:8000")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["scope"].split() == ["openid", "email", google_auth.GMAIL_READ, google_auth.CALENDAR_READ,
                                  google_auth.DRIVE_READ]
    assert q["include_granted_scopes"] == "true" and q["redirect_uri"].endswith("/sources/connectors/google-drive/callback")
    monkeypatch.setattr(google_auth, "TRANSPORT", FakeGoogle(scope=q["scope"]))
    asyncio.run(google_drive.exchange_code("c", state="d1"))
    assert google_auth.services() == ["gmail", "calendar", "drive"] and google_drive.is_connected()
    assert ADAPTERS["google-drive"] is google_drive and base.signs_in(google_drive)


def test_a_write_capable_drive_scope_is_refused(bank, monkeypatch):
    google_auth.save_client(__import__("test_google_calendar").CLIENT_JSON)
    google_drive.authorize_url("d2", base_url="http://127.0.0.1:8000")
    monkeypatch.setattr(google_auth, "TRANSPORT", FakeGoogle(scope="openid email https://www.googleapis.com/auth/drive"))
    with pytest.raises(base.ConnectorError):
        asyncio.run(google_drive.exchange_code("c", state="d2"))
    assert not google_drive.is_connected()


# --- reading ----------------------------------------------------------------------------------------------------------


def test_the_documents_the_person_owns_or_edited_lately_are_one_episode_each_and_nothing_else(bank):
    _signed_in(services=("drive",))
    server = FakeDrive({
        "own0000001": (doc("own0000001", "Own notes"), "First line.\nSecond line."),
        "edit000001": (doc("edit000001", "Shared plan", owned=False, mine_edit=5, editor="ana"), "A plan Ana wrote."),
        "oldedit001": (doc("oldedit001", "Stale", owned=False, mine_edit=200, modified=1, editor="ana"), "Not lately."),
        "others0001": (doc("others0001", "Not mine", owned=False, editor="ana"), "Someone else's."),
        "sheet00001": (doc("sheet00001", "A sheet", mime="application/vnd.google-apps.spreadsheet"), "x"),
        "oldown0001": (doc("oldown0001", "Old own", modified=400), "Long ago."),
    })
    out = _run(bank, server)
    assert out["status"] == "ok" and out["seen"] == 2
    assert set(_live(bank)) == {sid("own0000001"), sid("edit000001")}
    assert {r[0] for r in server.requests} == {"GET"}
    assert not any(r[1].endswith("/export") and "sheet" in r[1] for r in server.requests)
    own = _live(bank)[sid("own0000001")]
    assert own.frontmatter["doc_link"] == "https://docs.google.com/document/d/own0000001/edit"
    assert own.frontmatter["drive_file_id"] == "own0000001" and own.frontmatter["origin"] == "google-drive"
    assert "First line." in own.body


def test_whose_words_a_document_is_never_the_persons_own(bank):
    _signed_in(services=("drive",))
    server = FakeDrive({
        "mine000001": (doc("mine000001", "Mine", editor="me"), "Typed under my account."),
        "agent00001": (doc("agent00001", "Agent made", editor="me"), "Summary.\n\nGenerated with Claude Code"),
        "other00001": (doc("other00001", "Hers", owned=False, mine_edit=3, editor="ana"), "Ana last changed this."),
        "nobody0001": (doc("nobody0001", "Unknown", editor=None), "No editor known."),
        "pasted0001": (doc("pasted0001", "Transcript", editor="me"), "User: I will pay.\nAssistant: ok"),
    })
    _run(bank, server)
    live = _live(bank)
    kinds = {fid: [ln.split(":")[0] + (":" + ln.split(":")[1] if ln.startswith("speaker") else "") for ln in _lines(live[sid(fid)])]
             for fid in ("mine000001", "agent00001", "other00001", "nobody0001", "pasted0001")}
    assert kinds["mine000001"] == ["assistant"] and kinds["agent00001"] == ["assistant"]
    assert kinds["other00001"] == ["speaker:ana-example"] and kinds["nobody0001"] == ["assistant"]
    assert kinds["pasted0001"] == ["assistant"], "a pasted 'User:' line never opens a turn of the person's"
    for parsed in live.values():
        assert not any(ln.startswith("user:") for ln in _lines(parsed))


def test_a_changed_document_is_rewritten_in_place_and_a_trashed_one_is_tombstoned(bank):
    _signed_in(services=("drive",))
    server = FakeDrive({"doc0000001": (doc("doc0000001"), "Version one."), "doc0000002": (doc("doc0000002", "Two"), "Other.")})
    _run(bank, server)
    first = _live(bank)[sid("doc0000001")]
    server.requests.clear()
    server.files["doc0000001"] = (doc("doc0000001", "Project notes v2", modified=0), "Version two, longer.")
    server.changes = [{"fileId": "doc0000001", "file": {"id": "doc0000001", "mimeType": google_drive.DOC_MIME}},
                      {"fileId": "doc0000002", "file": {"id": "doc0000002", "trashed": True}}]
    out = _run(bank, server)
    assert out["status"] == "ok" and out["updated"] == 1 and out["removed"] == 1
    assert "/drive/v3/files" not in server.paths(), "the second sync follows Google's changes, not a new listing"
    second = _live(bank)[sid("doc0000001")]
    assert "Version two" in second.body and second.frontmatter["id"] == first.frontmatter["id"]
    assert _stored(bank)[sid("doc0000002")].frontmatter["source_deleted_at"] and len(_stored(bank)) == 2


def test_a_document_that_went_away_for_this_account_is_tombstoned_and_an_unchanged_one_is_a_skip(bank):
    _signed_in(services=("drive",))
    server = FakeDrive({"doc0000001": (doc("doc0000001"), "Same words.")})
    _run(bank, server)
    server.changes = [{"fileId": "doc0000001", "file": {"id": "doc0000001", "mimeType": google_drive.DOC_MIME}}]
    out = _run(bank, server)
    assert out["updated"] == 0 and out["new"] == 0
    server.files.pop("doc0000001")
    server.changes = [{"fileId": "doc0000001", "file": {"id": "doc0000001", "mimeType": google_drive.DOC_MIME}}]
    _run(bank, server)
    assert not _live(bank)


def test_a_long_document_is_cut_and_says_so_and_a_first_window_drains_over_several_syncs(bank, monkeypatch):
    _signed_in(services=("drive",))
    monkeypatch.setattr(google_drive, "MAX_DOCS_PER_SYNC", 2)
    files = {f"doc000000{i}": (doc(f"doc000000{i}", f"Doc {i}"), "Words. " * 10) for i in range(5)}
    files["doc0000000"] = (doc("doc0000000", "Huge"), "x " * (google_drive.DOC_CAP))
    server = FakeDrive(files)
    first = _run(bank, server)
    assert first["seen"] == 2 and "carries on" in (tier2.read_cursor("google-drive", bank) and
                                                    __import__("api.services.sync_state", fromlist=["x"]).read_sync_state(bank)["google-drive"].get("words", ""))
    _run(bank, server)
    _run(bank, server)
    assert len(_live(bank)) == 5
    huge = _live(bank)[sid("doc0000000")]
    assert "Cut here" in huge.body and len(huge.body) < google_drive.DOC_CAP + 2000


def test_only_get_on_the_read_list_and_never_a_files_bytes(bank):
    api = google_drive.Api(tier2.Client(google_drive, "t", FakeDrive({})))
    for bad in ("/drive/v3/files/abcdef123456/permissions", "/drive/v3/about", "/drive/v3/files/abcdef123456/copy",
                "/drive/v3/drives", "/gmail/v1/users/me/messages"):
        with pytest.raises(google_drive.WriteRefused):
            asyncio.run(api.get(bad))
    with pytest.raises(google_drive.WriteRefused):
        asyncio.run(api.get("/drive/v3/files/abcdef123456", alt="media"))


def test_a_refused_account_says_connect_again_and_the_row_is_off_without_its_service(bank):
    _signed_in(services=("gmail",))
    assert not google_drive.is_connected() and _run(bank, FakeDrive({}))["status"] == "skipped"
    _signed_in(services=("drive",))

    def answer(*a, **k):
        return tier2.Response(401, {"error": {"code": 401}})

    out = _run(bank, answer)
    assert out["status"] == "error" and "Connect Google Docs again" in out["error"]


def test_disconnecting_docs_keeps_the_other_rows_signed_in(bank, monkeypatch):
    _signed_in(services=("gmail", "drive"))
    fake = FakeGoogle(scope="")
    monkeypatch.setattr(google_auth, "TRANSPORT", fake)
    asyncio.run(google_drive.revoke())
    google_drive.forget()
    assert fake.revoked() == [] and google_auth.services() == ["gmail"]
    assert secrets.has_secret(google_auth.REFRESH_ENV)
