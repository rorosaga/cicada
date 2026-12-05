"""A phone picture he tagged becomes a Look (G191, owner 2026-12-05 evening): copied into the bank at 1280 px or less
with no EXIF, only the tagged one, only after the no-model check on the words the phone read, and a chat, an email or a
number stays out with a plain sentence on its own card. Synthetic bank, made-up pictures and words; no model."""
from __future__ import annotations

import json
import struct

import pytest

from _synthetic_bank import _bank  # noqa: F401
from api.services import (bank_index, demo_pictures, design_refs, image_decode, markdown_parser, picture_check,
                          save_looks)
from test_saved_images import _auth, _phone, server  # noqa: F401 — `server` is a fixture

BIG = demo_pictures.website((20, 22, 28), (29, 32, 41), (226, 230, 240), (124, 156, 255), width=2000, height=1400)


def _post(client, token, *, data=BIG, key="p1", text=None, reasons=("design",), taste=None):
    why = {"reasons": list(reasons), "text": "the grain on this", "at": "2026-12-01T09:00:00Z", **(taste or {})}
    files = {"file": ("IMG_0001.PNG", data, "image/png")}
    form = {"why": json.dumps(why)}
    if text:
        form.update({"text": text, "text_by": "vision"})
    r = client.post("/capture/file", files=files, data=form, headers={**_auth(token), "Idempotency-Key": key})
    assert r.status_code == 200, r.text
    return r.json()["episodeId"]


def _sleep(memory):
    from api.services import design_reading

    report = design_reading.Report()
    ledger = save_looks.offer(memory, report)
    if ledger is not None:
        save_looks.save_ledger(memory, ledger)
    bank_index.invalidate()
    return report


needs_decoder = pytest.mark.skipif(not image_decode.available(), reason="no image decoder on this host")


@needs_decoder
def test_a_tagged_phone_picture_becomes_a_look_shrunk_with_no_exif(server):
    client, _, memory = server
    _, token = _phone()
    ep = _post(client, token, text="Studio light\nSoft grain over everything")
    report = _sleep(memory)
    (ref,) = design_refs.list_refs(memory)
    assert report.written == 1 and ref.url is None and ref.note == "the grain on this"
    assert max(ref.image["width"], ref.image["height"]) <= save_looks.LOOK_SIDE
    kept = (memory / ref.image_path).read_bytes()
    assert kept[:3] == b"\xff\xd8\xff" and b"Exif" not in kept[:4096]
    assert save_looks.status(memory, ep) == {"state": "look", "id": ref.id, "message": "Saved to your Looks."}
    _sleep(memory)                                       # once
    assert len(design_refs.list_refs(memory)) == 1


@needs_decoder
def test_an_untagged_picture_is_never_a_look(server):
    client, _, memory = server
    _, token = _phone()
    _post(client, token, reasons=("read_later",))
    _sleep(memory)
    assert design_refs.list_refs(memory) == []


@needs_decoder
@pytest.mark.parametrize("words,why", [
    ("Maya\n10:41\nsee you at the studio\n10:42\nok\n10:43", picture_check.CHAT),
    ("From: bob-example@example.com\nSubject: the invoice\nHello", picture_check.EMAIL),
    ("Card number\n4242 4242 4242 4242", picture_check.NUMBER),
    ("Call +1 415 555 0134", picture_check.NUMBER),
    ("my password is Tr0ub4dor&3x9", picture_check.SENSITIVE),
])
def test_a_chat_an_email_or_a_number_stays_out_and_he_is_told(server, words, why):
    client, _, memory = server
    _, token = _phone()
    ep = _post(client, token, text=words)
    report = _sleep(memory)
    assert design_refs.list_refs(memory) == [] and report.written == 0
    status = save_looks.status(memory, ep)
    assert status["state"] == "out" and status["why"] == why and status["message"].endswith("Looks.")
    # The save's own card carries it, and a later Sleep does not try again.
    from api.services import post_card
    fm = bank_index.file(memory, "episodes", f"{ep}.md").frontmatter
    card = post_card.of(memory, ep, dict(fm), (memory / "episodes" / f"{ep}.md").read_text())
    assert card["look"]["why"] == why
    _sleep(memory)
    assert design_refs.list_refs(memory) == []


def test_ordinary_design_words_pass_the_check():
    for words in ("", "Pricing\n$49 per month\nStart free\nSince 2019", "Made in 2026\n12 projects\n3 designers"):
        assert picture_check.kept_out(words) is None


def test_metadata_segments_are_stripped_and_the_picture_still_starts_and_ends_right():
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, 4, 4, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    exif = b"\xff\xe1" + struct.pack(">H", 8) + b"Exif\x00\x00"
    jfif = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    jpg = b"\xff\xd8" + jfif + exif + sof + b"\xff\xda\x00\x02" + b"\x00\x01\x02" + b"\xff\xd9"
    out = picture_check.strip_jpeg_metadata(jpg)
    assert b"Exif" not in out and b"JFIF" in out and out.endswith(b"\xff\xd9") and sof in out
    assert picture_check.strip_jpeg_metadata(b"not a jpeg") == b"not a jpeg"
