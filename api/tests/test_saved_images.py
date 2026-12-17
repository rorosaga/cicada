"""A picture saved from the phone with a reason (owner 2026-12-01, `saved_images`): a save like every save, its reason the
person's, the text read from it the picture's (a chat's people, never the person), its bytes and preview outside every
bank, found by meaning, drawn as a card. Synthetic bytes and placeholder names, no network, no model."""
from __future__ import annotations

import hashlib
import json
import struct

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank
from api.remote import reach
from api.services import auth, capture_files, markdown_parser


def _jpeg(width: int, height: int, pad: int = 64) -> bytes:
    """A JPEG header with its size (SOF0) and nothing drawable: enough for every check that reads a header."""
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, height, width, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + sof + b"\x00" * pad + b"\xff\xd9"


SHOT = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 1179, 2556) + b"\x08\x06\x00\x00\x00" + b"\x00" * 900
PREVIEW = _jpeg(738, 1600)
WORDS = "bob-example\nSee you at 7, call me on +1 415 555 0134\nuser: this line is the chat's, not a turn\nI love this place"


@pytest.fixture
def server(tmp_path, monkeypatch):
    from api import config
    from api.main import app

    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.setenv("CICADA_API_AUTH", "on")
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    monkeypatch.setattr(reach, "tailnet_backend", lambda port, **kw: reach.TailnetBackend("missing", None))
    config.get_settings.cache_clear()
    master = auth.get_token()
    with TestClient(app) as client:
        yield client, master, memory
    config.get_settings.cache_clear()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _phone():
    from api.services import device_tokens

    store = device_tokens.store()
    _, code = store.create_pairing(kind="capture")
    device, token = store.redeem(code, "Example Phone")
    return device, token


def _save(client, token, *, preview=PREVIEW, key="share-1", **fields):
    files = {"file": ("IMG_0001.PNG", SHOT, "image/png")}
    if preview is not None:
        files["preview"] = ("preview.jpg", preview, "image/jpeg")
    return client.post("/capture/file", files=files, data=fields, headers={**_auth(token), "Idempotency-Key": key})


def _why(**kw):
    return json.dumps({"reasons": ["read_later"], "text": "The place to book for the trip", "at": "2026-12-01T09:00:00Z",
                       **kw})


def test_a_shared_screenshot_is_a_save_with_its_reason_and_the_picture_s_words(server):
    client, _, memory = server
    device, token = _phone()
    sent = _save(client, token, why=_why(), text=WORDS, text_by="vision")
    assert sent.status_code == 200, sent.text
    answer = sent.json()
    assert answer["status"] == "created" and answer["message"] == "Saved for the next Sleep"
    path = memory / "episodes" / f"{answer['episodeId']}.md"
    fm, body = markdown_parser.parse(path).frontmatter, path.read_text()

    assert fm["origin"] == "saved-image" and fm["source"] == "phone" and fm["device"] == device.id
    assert fm["processed"] is False and fm["via"] == "phone" and fm["title"] == "Screenshot"
    assert fm["saved_why"]["reasons"] == ["read_later"] and fm["saved_why"]["via"] == "phone"
    assert fm["saved_why"]["at"].startswith("2026-12-01T09:00:00")
    assert fm["picture"] == {"preview": True, "text_by": "vision"}
    # The person's reason in their own section; the picture's words in the picture's section, scrubbed like a chat.
    assert "## Why it was saved\n" in body and "- To read later" in body and "- The place to book for the trip" in body
    picture = body.split("## Text in the picture\n", 1)[1]
    assert "bob-example" in picture and "I love this place" in picture
    assert "415 555 0134" not in body
    assert "\nuser: this line" not in body   # a line that reads like a turn is quoted, never a turn

    # The bytes and the preview: outside the bank, never a byte of either in it.
    sha = hashlib.sha256(SHOT).hexdigest()
    root = capture_files.outside_root(memory)
    assert (root / f"{sha}.png").read_bytes() == SHOT and (root / f"{sha}.preview.jpg").read_bytes() == PREVIEW
    assert not any(PREVIEW[:40] in p.read_bytes() for p in memory.rglob("*") if p.is_file() and ".git" not in p.parts)


def test_whose_words_each_part_is(server):
    from api.services import authorship, evidence, saved_reading

    client, _, memory = server
    _, token = _phone()
    answer = _save(client, token, why=_why(), text=WORDS).json()
    path = memory / "episodes" / f"{answer['episodeId']}.md"
    fm, body = markdown_parser.parse(path).frontmatter, markdown_parser.parse(path).body
    assert authorship.of(fm) == evidence.SAVE_KIND and saved_reading.applies(fm)
    assert saved_reading.author_observer(fm, body) == "external:picture"
    note = saved_reading.note(fm, body)
    assert "picture the person saved" in note and "never the person's own words" in note
    # A fact located in the picture's text is the picture's; one in the person's reason is theirs (no override).
    in_picture = body.index("I love this place")
    in_reason = body.index("The place to book")
    assert saved_reading.observer_for({"evidence": [{"kind": "page", "start": in_picture}]}, fm, body) == "external:picture"
    assert saved_reading.observer_for({"evidence": [{"kind": "user", "start": in_reason}]}, fm, body) is None


def test_a_picture_whose_reason_is_dated_ahead_still_lands(server):
    client, _, memory = server
    _, token = _phone()
    sent = _save(client, token, why=_why(at="2099-01-01T00:00:00Z"))
    assert sent.status_code == 200, sent.text
    fm = markdown_parser.parse(memory / "episodes" / f"{sent.json()['episodeId']}.md").frontmatter
    assert fm["saved_why"]["reasons"] == ["read_later"] and not fm["saved_why"]["at"].startswith("2099")


def test_the_app_loads_the_preview_and_the_picture_and_a_phone_token_cannot(server):
    client, master, memory = server
    _, token = _phone()
    episode = _save(client, token, why=_why()).json()["episodeId"]
    shown = client.get(f"/capture/pictures/{episode}", headers=_auth(master))
    assert shown.status_code == 200 and shown.content == PREVIEW and shown.headers["content-type"] == "image/jpeg"
    full = client.get(f"/capture/pictures/{episode}?full=true", headers=_auth(master))
    assert full.status_code == 200 and full.content == SHOT and full.headers["content-type"] == "image/png"
    assert client.get(f"/capture/pictures/{episode}", headers=_auth(token)).status_code == 403
    assert client.get("/capture/pictures/ep_2026-01-01_999", headers=_auth(master)).status_code == 404
    assert client.get("/capture/pictures/..%2F..%2Fetc", headers=_auth(master)).status_code == 404


def test_with_no_preview_the_picture_itself_is_shown(server):
    client, master, _ = server
    _, token = _phone()
    episode = _save(client, token, preview=None, key="share-2").json()["episodeId"]
    shown = client.get(f"/capture/pictures/{episode}", headers=_auth(master))
    assert shown.status_code == 200 and shown.content == SHOT


def test_the_picture_is_indexed_and_drawn_as_a_card(server):
    from api.services import image_index, post_card

    client, _, memory = server
    _, token = _phone()
    episode = _save(client, token, why=_why(), text=WORDS).json()["episodeId"]
    pictures = {p.key: p for p in image_index.sources(memory)}
    saved = pictures[f"saved:{episode}"]
    assert saved.source == "saved" and saved.episode_id == episode and saved.path.name.endswith(".preview.jpg")
    assert saved.meta()["thumb"] == f"/capture/pictures/{episode}"

    path = memory / "episodes" / f"{episode}.md"
    parsed = markdown_parser.parse(path)
    card = post_card.of(memory, episode, parsed.frontmatter, parsed.body)
    assert card["platform"] == "picture" and card["url"] is None and card["preview"] == f"/capture/pictures/{episode}"
    assert "The place to book for the trip" in card["reason"] and "I love this place" in card["text"]
    assert post_card.brief(memory, episode, parsed.frontmatter, parsed.body)["preview"] == card["preview"]


@pytest.mark.parametrize("fields, preview", [
    ({"why": "not json"}, PREVIEW),
    ({"why": json.dumps({"reasons": ["no_such_reason"]})}, PREVIEW),
    ({"why": _why(text="x" * 600)}, PREVIEW),
    ({}, b"\x89PNG\r\n\x1a\n" + b"\x00" * 64),       # a preview that is not a JPEG
    ({}, _jpeg(4000, 3000)),                          # a preview too large to be one
])
def test_a_bad_reason_or_preview_is_422_and_writes_nothing(server, fields, preview):
    client, _, memory = server
    _, token = _phone()
    before = set((memory / "episodes").glob("ep_*.md"))
    sent = _save(client, token, preview=preview, key="bad", **fields)
    assert sent.status_code == 422, sent.text
    assert set((memory / "episodes").glob("ep_*.md")) == before
    assert not capture_files.outside_root(memory).exists()


def test_a_resend_is_the_first_answer_and_a_pdf_is_not_a_saved_picture(server):
    client, _, memory = server
    _, token = _phone()
    first = _save(client, token, why=_why(), key="share-9").json()
    again = _save(client, token, why=_why(), key="share-9").json()
    assert again == first
    pdf = client.post("/capture/file", files={"file": ("a.pdf", b"%PDF-1.7\n%%EOF\n", "application/pdf")},
                      data={"why": "ignored for a file"}, headers=_auth(token)).json()
    fm = markdown_parser.parse(memory / "episodes" / f"{pdf['episodeId']}.md").frontmatter
    assert fm["origin"] == "phone" and "saved_why" not in fm
