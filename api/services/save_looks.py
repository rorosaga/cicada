"""Design saves become looks at Sleep (G191, owner 2026-12-05: "a save with The design or any taste chip becomes a Look").

A link he saved with *The design* ticked, any taste chip (Feels, Feels like, Ingredients) or **Not for me** is offered
to ``design_refs`` once, at Sleep, as a look: the page's own stored preview (the media page's picture, rung 4 of the
one picture precedence: ``media_preview.stored_file``) as its picture, his reason's words as its note, and his taste
(``stance``, ``felt``, ``felt_like``, ``ingredients``) on the record through ``design_refs.set_taste``. ``design_refs`` stays
the one writer of looks and technique files; this module only decides which saves and hands them over.

* **By code, no model**: nothing is read or fetched here. A save whose page has no stored preview yet waits for a later
  night (the preview is fetched by its own gate); one whose preview is not a PNG or a JPEG is held.
* **Once**: the offered saves are kept outside the bank (``$CICADA_HOME/save-looks/<bank>.json``), so a look he removes
  is never made again. A save whose look exists already (the same link) gets his taste on that look instead.
* **Later answers follow**: a save already offered whose taste changed (a new answer, an edit) updates its look.
* **A phone picture he tagged is offered too** (owner 2026-12-05 evening, an amendment to the Looks ruling): only the
  picture carrying *The design* or a taste chip, and only after ``picture_check`` passes (no model: the words the phone
  read on the device, so a chat, an email or a number stays out). The look's picture is a **copy**, shrunk to
  :data:`LOOK_SIDE` a side, re-encoded as a JPEG with no EXIF; the original stays outside the bank where it always was.
  One that stays out is kept in the ledger as ``out:<why>`` and :func:`status` says so on the save's own card.
* At most :data:`PER_RUN` new looks a night, newest saves first, so a bank with many old design saves grows slowly.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from loguru import logger

from api.services import bank_index, design_refs, saved_why

#: New looks made from saves in one Sleep.
PER_RUN = 20
#: A phone picture's copy in the bank: at most this many pixels on its long side (owner 2026-12-05).
LOOK_SIDE = 1280
OUT = "out:"
#: The four reasons' key that makes a save a design save.
DESIGN = "design"


def _ledger_path(memory_path) -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "save-looks" / f"{Path(memory_path).name}.json"


def load_ledger(memory_path) -> dict[str, str]:
    """``{episode id: look id}``; ``""`` for a save that is held (its picture cannot be a look)."""
    try:
        data = json.loads(_ledger_path(memory_path).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    got = data.get("offered") if isinstance(data, dict) else None
    return {str(k): str(v or "") for k, v in got.items()} if isinstance(got, dict) else {}


def save_ledger(memory_path, ledger: dict[str, str]) -> None:
    """Keep what was offered: called once tonight's looks are committed, so a failed commit offers them again."""
    path = _ledger_path(memory_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"offered": ledger}, sort_keys=True), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    except OSError as exc:
        logger.warning(f"save looks: ledger not written ({type(exc).__name__})")


def taste_of(records: list[dict]) -> dict:
    """His taste across a save's answers (oldest first): every feeling, reference and ingredient he gave, and the
    newest answer's stance."""
    out: dict = {"felt": [], "felt_like": [], "ingredients": []}
    for record in records:
        for key, row in (("felt", "feels"), ("felt_like", "feels_like"), ("ingredients", "ingredients")):
            for label in record.get(row) or ():
                label = " ".join(str(label or "").split())
                if label and label.casefold() not in {x.casefold() for x in out[key]}:
                    out[key].append(label)
    out["stance"] = design_refs.REJECT if records and records[-1].get("stance") == design_refs.REJECT else "like"
    return out


def _picture_words(entry) -> str:
    """The words the phone read from a saved picture (its own section, never the person's)."""
    from api.services import markdown_parser, saved_images

    try:
        body = markdown_parser.parse(entry.path, ledger=False).body or ""
    except Exception:  # noqa: BLE001 — unreadable: no words to check
        return ""
    head = saved_images.TEXT_HEADING
    if head not in body:
        return ""
    rest = body.split(head, 1)[1].lstrip("\n")
    return rest.split("\n## ", 1)[0].strip()


def _scan(entries) -> list[dict]:
    """The saves that qualify, newest answer first: ``{episode, url, page, title, text, taste, at}``; a phone picture
    has ``url`` None, its stored ``sha256`` and the ``words`` the phone read from it."""
    from api.services import saved_images

    out = []
    for entry in entries:
        fm = entry.frontmatter or {}
        if not (fm.get("saved_why") or fm.get(saved_why.EARLIER_KEY)):
            continue
        url = str(fm.get("url") or "")
        picture = saved_images.is_saved_image(fm) and not fm.get("deleted")
        if not picture and not url.startswith(("http://", "https://")):
            continue   # a note: never a look
        if picture:
            url = ""
        records = saved_why.records_of(fm)
        taste = taste_of(records)
        design = any(DESIGN in (r.get("reasons") or ()) for r in records)
        if not (design or taste["stance"] == design_refs.REJECT
                or any(taste[k] for k in ("felt", "felt_like", "ingredients"))):
            continue
        text = next((str(r.get("text") or "") for r in reversed(records) if r.get("text")), "")
        out.append({"episode": entry.path.stem, "url": url or None,
                    "page": None if picture else str(fm.get("media_entity_id") or "") or None,
                    "title": str(fm.get("title") or ""), "text": text, "taste": taste, "picture": picture,
                    "words": _picture_words(entry) if picture else "", "fm": fm if picture else None,
                    "at": str(records[-1].get("at") or "") if records else ""})
    out.sort(key=lambda c: (c["at"], c["episode"]), reverse=True)
    return out


def candidates(memory_path) -> list[dict]:
    return bank_index.derived(Path(memory_path), "episodes", "save_looks", _scan)


def _picture(memory_path, page: str | None) -> bytes | None:
    from api.services import logo_service, media_preview

    if not page:
        return None
    path = media_preview.stored_file(logo_service.bank_name(Path(memory_path)), page)
    if path is None or path.suffix.lower().lstrip(".") not in ("png", "jpg", "jpeg"):
        return None
    try:
        return path.read_bytes()
    except OSError:
        return None


def _note(report, memory_path, rels: list[str]) -> None:
    from api.services import design_reading

    design_reading._snapshot(Path(memory_path), report, rels)


def _offer_picture(memory_path, report, cand: dict, ledger: dict[str, str], techniques: list[str]) -> bool:
    """One tagged phone picture: kept out (``out:<why>``) or copied into the bank as a look. True when a look was made.
    The check comes first and reads only the words the phone read on the device; the copy is made only after it passes."""
    from api.services import image_decode, picture_check, saved_images

    why = picture_check.kept_out(cand["words"])
    if why is not None:
        ledger[cand["episode"]] = OUT + why
        return False
    original = saved_images.stored_original(memory_path, cand["fm"])
    data = None
    if original is not None:
        try:
            data = picture_check.strip_jpeg_metadata(image_decode.shrink_jpeg(original.read_bytes(), LOOK_SIDE) or b"") or None
        except OSError:
            data = None
    if data is None:
        if original is None:
            return False   # not on this Mac (yet): a later night
        ledger[cand["episode"]] = OUT + picture_check.COPY
        return False
    _note(report, memory_path, techniques)
    result = design_refs.add_ref(memory_path, image=data, url=None, title=None, note=cand["text"] or None, via="save",
                                 entity=None, attach_auto=False, note_by=design_refs.USER)
    action = result.get("action")
    if action == "duplicate":
        ledger[cand["episode"]] = str(result.get("id") or "")
        return False
    if action != "added":
        ledger[cand["episode"]] = OUT + picture_check.COPY
        return False
    ref = result["ref"]
    for rel in result.get("paths") or []:
        report.before.setdefault(rel, None)
    report.paths += result.get("paths") or []
    got = design_refs.set_taste(memory_path, ref.id, cand["taste"])
    report.paths += got.get("paths") or []
    ledger[cand["episode"]] = ref.id
    return True


def status(memory_path, episode_id: str) -> dict | None:
    """What became of a tagged phone picture, for its own card: ``{"state": "look", "id"}`` or ``{"state": "out",
    "why", "message"}``; None while it is waiting or was never offered. Reads the ledger only."""
    from api.services import picture_check

    value = load_ledger(memory_path).get(episode_id)
    if not value:
        return None
    if value.startswith(OUT):
        why = value[len(OUT):]
        return {"state": "out", "why": why, "message": picture_check.MESSAGES.get(why, "")}
    return {"state": "look", "id": value, "message": "Saved to your Looks."}


def offer(memory_path, report) -> dict[str, str] | None:
    """Offer tonight's design saves to ``design_refs`` (see the module). ``report`` is a ``design_reading.Report``: its
    ``paths`` are what to commit, ``before`` what a failed commit puts back. Returns the ledger to keep once that commit
    is made (:func:`save_ledger`), or None when nothing changed. Never raises."""
    memory_path = Path(memory_path)
    try:
        todo = candidates(memory_path)
    except Exception as exc:  # noqa: BLE001 — a save that cannot be read is no look, never a failed Sleep
        logger.info(f"save looks: scan failed ({type(exc).__name__})")
        return None
    if not todo:
        return None
    ledger = load_ledger(memory_path)
    by_url = {design_refs.clean_url(r.url): r for r in design_refs.list_refs(memory_path) if r.url}
    techniques = [f"{design_refs.DESIGN_DIR}/{design_refs.TECHNIQUES_DIR}/{f.name}"
                  for f in (memory_path / design_refs.DESIGN_DIR / design_refs.TECHNIQUES_DIR).glob("*.md")]
    made = 0
    changed = False
    for cand in todo:
        try:
            ref_id = ledger.get(cand["episode"])
            if ref_id is None and cand["url"]:
                existing = by_url.get(design_refs.clean_url(cand["url"]))
                if existing is not None:
                    ref_id = ledger[cand["episode"]] = existing.id
                    changed = True
            if ref_id is not None:
                # Offered before: his taste follows his latest answers; a removed or held look stays gone.
                if ref_id and not ref_id.startswith(OUT) and design_refs.get_ref(memory_path, ref_id) is not None:
                    _note(report, memory_path, [f"{design_refs.DESIGN_DIR}/{ref_id}.md", *techniques])
                    got = design_refs.set_taste(memory_path, ref_id, cand["taste"])
                    report.paths += got.get("paths") or []
                continue
            if made >= PER_RUN:
                continue
            if cand["picture"]:
                if _offer_picture(memory_path, report, cand, ledger, techniques):
                    made += 1
                changed = True
                continue
            data = _picture(memory_path, cand["page"])
            if data is None:
                continue   # no stored preview yet: a later night
            page = cand["page"] if design_refs.page_exists(memory_path, cand["page"]) else None
            if page:
                _note(report, memory_path, [f"entities/{page}.md"])
            _note(report, memory_path, techniques)
            # Only on the save's own page (snapshotted above), never one found by site: what a failed commit puts back
            # is then exactly what was touched.
            result = design_refs.add_ref(memory_path, image=data, url=cand["url"], title=cand["title"] or None,
                                         note=cand["text"] or None, via="save", entity=page, attach_auto=False,
                                         note_by=design_refs.USER)
            if result.get("action") != "added":
                ledger[cand["episode"]] = ""   # the picture cannot be a look: held, never tried again
                changed = True
                continue
            ref = result["ref"]
            for rel in result.get("paths") or []:
                report.before.setdefault(rel, None)   # new files: a failed commit removes them
            report.paths += result.get("paths") or []
            got = design_refs.set_taste(memory_path, ref.id, cand["taste"])
            report.paths += got.get("paths") or []
            ledger[cand["episode"]] = ref.id
            by_url[design_refs.clean_url(cand["url"])] = ref
            made += 1
            changed = True
        except Exception as exc:  # noqa: BLE001 — one save never stops the rest
            logger.info(f"save looks: one save skipped ({type(exc).__name__})")
    report.paths[:] = list(dict.fromkeys(report.paths))
    report.written = made
    return ledger if changed else None
