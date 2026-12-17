"""Why a look works (owner 2026-12-05, G196): Sleep reads each saved look once and says what it does to the person
looking, the moves that do it, why they work and what the look says, so the person and their agents can reuse the
idea instead of copying the surface.

The owner, on a reel about classifying visuals by mechanism: "following some of the teachings explained in the video and
seamlessly integrating in a way that makes sense with our memory framework". What is taken is the approach (the
mechanism behind an image, not its style or era); no category list ships here. The names of the moves are the
person's vocabulary as it grows: each reading is shown the names the earlier ones used and reuses one when it is the
same move, and a move two looks share gets a file of its own (``design_refs.sync_techniques``).

**Where it runs.** Never at capture (no model at capture). Sleep's tail reads at most :data:`PER_RUN` looks a night on
the person's engine (its main model: a look is read once, and a wrong reading would be repeated by every agent that
reuses it), a scheduled run on a plan only through ruling 4b's switch, a plan limit a pause. The person's click
(``POST /design/{id}/read``) runs the same read for one look. An agent that saves a look may write its own reading
(``cicada_save_design(reading=...)``), shown as that agent's; Sleep never reads over it.

**The pictures (ruling 68 (e) amended for Looks, owner 2026-12-05: "yes of course, and several pictures if needed").**
A look's pictures (its screenshot, then the save's other pictures) go to the engine, at most :data:`MAX_PICTURES`, each
shrunk to :data:`PICTURE_SIDE`, only to an engine that takes images. ``CICADA_LOOK_PICTURES=off`` (or an engine that
takes none) reads the look from its words alone (title, site, the person's note, an agent's note, the palette's words,
the page's type) and the reading says so (``basis: words``); a reading with nothing to go on writes nothing. A look read
from its words is read once more from its pictures when they can go.

**Once per version.** ``of`` is a hash of what was read (the screenshot's hash, the title, the note, the basis), so the
same look is never read twice, a changed note is read again, and a failure is tried at most :data:`MAX_FAILS` times
(the state lives outside every bank, ``$CICADA_HOME/look-reads/<bank>.json``).

Never raises into the cycle."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from loguru import logger

from api.services import agent_name
from api.services import design_refs, episode_scrub

STAGE = "look_read"
TRIGGER = "sleep/look-read"
TRIGGER_CLICK = "design/read"
PER_RUN = 6
MAX_FAILS = 3
TIMEOUT_S = 180
PICTURES_ENV = "CICADA_LOOK_PICTURES"
#: At most this many pictures of one look go to the engine (owner 2026-12-05, "several pictures if needed"): about
#: 1,400 input tokens each at 1,280 px, so ~6,000 a look.
MAX_PICTURES = 4
#: The longest side of the picture an engine is shown (a screenshot is up to 2560 px; detail past this adds tokens,
#: not understanding of the layout).
PICTURE_SIDE = 1280

AIM_CHARS = 200
NAME_CHARS = 48
NAME_WORDS = (2, 6)
HOW_CHARS = 240
WHY_CHARS = 400
SAYS_CHARS = 300
MAX_MOVES = 3

SYSTEM = (
    "You read a look the person saved because they liked it: a screenshot of a site, a screen or an image. Say how "
    "it works on someone looking at it, never its style, era or trend. Answer four things.\n"
    "aim: what the look does to the person looking, in one plain sentence (what they notice first, what they connect, "
    "what order they read it in, or what idea they take away).\n"
    "moves: one to three techniques that do it. A move is something a designer could reuse on a different subject "
    "in a different style. Name each in 2 to 5 plain lowercase words, and say in one sentence how this look does it. "
    "When a move is the same as one of the names already used, use that name exactly; otherwise write a new one.\n"
    "why: in one or two sentences, why the moves work on a viewer.\n"
    "says: in one sentence, what the look communicates about the thing it shows.\n"
    "Only describe what is in front of you. If you cannot tell how the look works, answer {\"aim\": \"\"}.\n"
    "Answer with JSON only: {\"aim\": \"...\", \"moves\": [{\"name\": \"...\", \"how\": \"...\"}], \"why\": \"...\", "
    "\"says\": \"...\"}."
)
WORDS_ONLY = ("You cannot see the picture: you have only the words below. Read only what they show, and answer "
              "{\"aim\": \"\"} when they do not say enough to tell how the look works.")


def pictures_allowed(environ=os.environ) -> bool:
    """Whether a look's pictures go to the engine: on (ruling 68 (e) amended for Looks, owner 2026-12-05: "yes of
    course, and several pictures if needed"); ``CICADA_LOOK_PICTURES=off`` reads looks from their words alone."""
    return str(environ.get(PICTURES_ENV, "") or "").strip().lower() not in ("0", "off", "false", "no")


def engine_sees_pictures(resolved) -> bool:
    """Whether the engine takes a picture in a call: the Claude plan and a Claude key do, a key whose model the
    routing library knows takes images does; the other plans' tools are text only here."""
    mode = str(getattr(resolved, "llm_mode", "") or "").strip().lower()
    if mode == "agent":
        return True
    if mode != "byok":
        return False
    model = str(getattr(resolved, "litellm_model", "") or "")
    from api.services import direct_engines

    if direct_engines.for_model(model) is not None:
        return True
    try:
        from api.services.price_supplement import load_litellm
        litellm = load_litellm()

        return bool(litellm.supports_vision(model=model))
    except Exception:  # noqa: BLE001 — an unknown model takes no picture
        return False


# --------------------------------------------------------------------------- the answer


def _scrubbed(text: str, cap: int, bank: str | None) -> str:
    """Scrubbed, one line, and at most ``cap`` characters, cut at a word with an ellipsis (never mid-word)."""
    cleaned, n = episode_scrub.scrub(" ".join(str(text or "").split()))
    episode_scrub.record("design", n, bank=bank)
    cleaned = cleaned.strip()
    if len(cleaned) <= cap:
        return cleaned
    cut = cleaned[: cap - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}…"


def clean(raw, *, bank: str | None = None) -> tuple[dict, list[str]]:
    """A reading as stored (``aim``, ``moves``, ``why``, ``says``), or ``{}`` with the problems, from an engine's or
    an agent's answer. Every text is scrubbed and bounded; a move name is plain lowercase words."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        return {}, ["not an object"]
    aim = _scrubbed(raw.get("aim"), AIM_CHARS, bank)
    if not aim:
        return {}, ["no aim"]
    moves: list[dict] = []
    seen: set[str] = set()
    for m in raw.get("moves") or []:
        if not isinstance(m, dict):
            continue
        name = " ".join(_scrubbed(m.get("name"), NAME_CHARS * 2, bank).lower().split())
        words = name.split()
        if not (NAME_WORDS[0] <= len(words) <= NAME_WORDS[1]) or len(name) > NAME_CHARS:
            problems.append("a move's name is not 2 to 6 short words")
            continue
        key = design_refs.technique_key(name)
        if not key or key in seen:
            continue
        seen.add(key)
        moves.append({"name": name, "how": _scrubbed(m.get("how"), HOW_CHARS, bank)})
        if len(moves) == MAX_MOVES:
            break
    out = {"aim": aim, "moves": moves}
    if why := _scrubbed(raw.get("why"), WHY_CHARS, bank):
        out["why"] = why
    if says := _scrubbed(raw.get("says"), SAYS_CHARS, bank):
        out["says"] = says
    return out, problems


def _reuse_names(reading: dict, names: list[str]) -> dict:
    """A move whose key equals a name already used takes that name's exact spelling (one move, one name)."""
    known = {design_refs.technique_key(n): n for n in names}
    for m in reading.get("moves") or []:
        m["name"] = known.get(design_refs.technique_key(m["name"]), m["name"])
    return reading


def fingerprint(ref: design_refs.Reference, basis: str) -> str:
    """What a reading read: the picture, the title, the note and how it was seen."""
    raw = json.dumps([(ref.image or {}).get("sha256"), ref.title, ref.note, ref.note_by, basis,
                      *[m.get("sha256") for m in ref.more_images]], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------- the call


def describe(ref: design_refs.Reference) -> str:
    """What the engine is told about a look in words (never its link's path or query: the site alone)."""
    lines = []
    if ref.title:
        lines.append(f"Title: {ref.title}")
    if ref.site:
        lines.append(f"Site: {ref.site}")
    explored = ref.extra.get("explored") if isinstance(ref.extra.get("explored"), dict) else None
    if explored and explored.get("page_kind"):
        lines.append(f"Page: the {explored['page_kind']} page")
    if ref.note:
        whose = "The person's own words" if ref.note_by == design_refs.USER else f"{agent_name.cap(agent_name.possessive(design_refs.agent_label(ref.note_by)))} note"
        lines.append(f"{whose} on why it was saved: {' '.join(ref.note.split())[:1200]}")
    if ref.look:
        lines.append("Colour, read from the pixels: " + ", ".join(ref.look))
    roles = [f"{c.get('role')} {c.get('hex')}" for c in ref.palette[:6] if c.get("role")]
    if roles:
        lines.append("Colours by role: " + "; ".join(roles))
    types = (ref.computed or {}).get("type") or {}
    if types:
        lines.append("Type: " + "; ".join(
            f"{role} {t.get('generic') or t.get('family') or '?'}"
            + (f" {t['size']:g}px" if isinstance(t.get("size"), (int, float)) else "")
            + (f" weight {t['weight']}" if t.get("weight") else "")
            for role, t in list(types.items())[:6]))
    return "\n".join(lines)


def look_pictures(memory_path, ref: design_refs.Reference) -> list[tuple[str, bytes]]:
    """The look's pictures as the engine sees them, the screenshot first, at most :data:`MAX_PICTURES`: each shrunk
    to :data:`PICTURE_SIDE` as a JPEG (the original when it cannot be shrunk). Empty when none is here."""
    from api.services import image_decode

    out = []
    for path, media in design_refs.picture_files(memory_path, ref)[:MAX_PICTURES]:
        data = path.read_bytes()
        try:
            small = image_decode.shrink_jpeg(data, PICTURE_SIDE)
        except Exception:  # noqa: BLE001 — the original is sent when it cannot be shrunk
            small = None
        out.append(("image/jpeg", small) if small else (media, data))
    return out


def build_messages(ref: design_refs.Reference, names: list[str], pics: list[tuple[str, bytes]] | None) -> list[dict]:
    known = ("Names already used for moves (reuse one when it is the same move): " + "; ".join(names)) if names \
        else "No moves have been named yet."
    words = describe(ref)
    text = f"{known}\n\nThe look:\n{words}" if words else f"{known}\n\nThe look has no words beside its picture."
    if not pics:
        return [{"role": "system", "content": f"{SYSTEM}\n{WORDS_ONLY}"}, {"role": "user", "content": text}]
    if len(pics) > 1:
        text = f"The look is {len(pics)} pictures of one save, in order.\n\n{text}"
    parts = [{"type": "image_url", "image_url": {"url": f"data:{media};base64,{base64.b64encode(data).decode('ascii')}"}}
             for media, data in pics[:MAX_PICTURES]]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": [*parts, {"type": "text", "text": text}]}]


def _text_of(messages: list[dict]) -> str:
    out = []
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, list):
            out += [p.get("text") for p in c if isinstance(p, dict) and isinstance(p.get("text"), str)]
    return "\n".join(out)


async def ask(settings, fn: Callable[..., Any], messages: list[dict]) -> tuple[dict | None, str | None]:
    """One call: ``(answer or None, the model that answered)``. A plan limit raises (the caller pauses)."""
    from api.services import engine_identity, json_parse, web_lookup

    resp = await asyncio.to_thread(fn, messages=messages, timeout=TIMEOUT_S)
    model = web_lookup._model_of(resp)
    try:
        parsed = json_parse.parse_json_object(web_lookup._content(resp))
    except Exception:  # noqa: BLE001 — an answer that is not JSON writes nothing
        return None, model
    plan_ids = await engine_identity.aidentities(settings)
    if plan_ids and engine_identity.leaks(parsed, _text_of(messages), plan_ids):
        return None, model
    return parsed, model


# --------------------------------------------------------------------------- what is left to read


def _state_path(memory_path) -> Path:
    from api.services import runtime_layout

    return runtime_layout.cicada_home() / "look-reads" / f"{Path(memory_path).name}.json"


def load_state(memory_path) -> dict:
    try:
        data = json.loads(_state_path(memory_path).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(memory_path, state: dict) -> None:
    path = _state_path(memory_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(state, sort_keys=True), "utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.debug(f"look read: state not saved ({type(exc).__name__})")


def basis_for(ref: design_refs.Reference, *, pictures: bool) -> str:
    return "picture" if pictures and ref.image_path else "words"


def due(ref: design_refs.Reference, state: dict, *, pictures: bool, force: bool = False) -> bool:
    """Whether Sleep reads this look: never over an agent's reading; a Sleep reading only when what it read changed
    (a new note, the picture now allowed); a look whose words gave nothing waits for something new; a failing one at
    most :data:`MAX_FAILS` times."""
    reading = ref.reading or {}
    if reading and reading.get("by") not in (None, "", "sleep"):
        return False
    basis = basis_for(ref, pictures=pictures)
    of = fingerprint(ref, basis)
    if force:
        return True
    if reading and reading.get("of") == of:
        return False
    if reading and reading.get("basis") == "picture" and basis == "words" and \
            reading.get("of") == fingerprint(ref, "picture"):
        return False   # the switch went off: a reading from the picture still stands
    mine = state.get(ref.id) or {}
    if mine.get("of") == of and (mine.get("empty") or int(mine.get("fails") or 0) >= MAX_FAILS):
        return False
    return True


def candidates(memory_path, *, pictures: bool, cap: int) -> list[design_refs.Reference]:
    state = load_state(memory_path)
    return [r for r in design_refs.list_refs(memory_path) if due(r, state, pictures=pictures)][:cap]


# --------------------------------------------------------------------------- one read


@dataclass
class Report:
    looked: int = 0
    written: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    paths: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    engine: str | None = None
    reason: str | None = None
    before: dict[str, bytes | None] = field(default_factory=dict)
    settled_items: list[str] = field(default_factory=list)   # web_lookup.restore's hook: never used here

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1


def _snapshot(memory_path: Path, report: Report, rels: list[str]) -> None:
    for rel in rels:
        if rel in report.before:
            continue
        path = memory_path / rel
        try:
            report.before[rel] = path.read_bytes() if path.is_file() else None
        except OSError:
            report.before[rel] = None


def _techniques_now(memory_path: Path) -> list[str]:
    folder = memory_path / design_refs.DESIGN_DIR / design_refs.TECHNIQUES_DIR
    return [f"{design_refs.DESIGN_DIR}/{design_refs.TECHNIQUES_DIR}/{f.name}" for f in folder.glob("*.md")] \
        if folder.is_dir() else []


def _note(memory_path: Path, ref_id: str, of: str, **fields) -> None:
    state = load_state(memory_path)
    prev = state.get(ref_id) or {}
    entry = {"of": of, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if "fails" in fields:
        entry["fails"] = (int(prev.get("fails") or 0) + 1) if prev.get("of") == of else 1
    if fields.get("empty"):
        entry["empty"] = True
    state[ref_id] = entry
    save_state(memory_path, state)


def write_reading(memory_path: Path, ref: design_refs.Reference, reading: dict, report: Report) -> bool:
    """Store one reading through the one writer, snapshotting every file it may touch first (a failed commit puts
    them back, ``web_lookup.restore``). Also links the projects the person's own note names."""
    from api.services import page_lock

    _snapshot(memory_path, report, [ref.path, *_techniques_now(memory_path)])
    with page_lock.page_lock(memory_path):
        result = design_refs.set_reading(memory_path, ref.id, reading)
    if result["action"] == "unchanged":
        return True
    if result["action"] != "read":
        return False
    paths = list(result["paths"])
    for rel in paths:
        report.before.setdefault(rel, None)   # a technique file this read made is removed on a failed commit
    wanted = projects_named(memory_path, result["ref"])
    if wanted:
        pages = [f"entities/{p}.md" for p in dict.fromkeys([*ref.projects, *wanted])]
        _snapshot(memory_path, report, [ref.path, *pages])
        with page_lock.page_lock(memory_path):
            linked = design_refs.set_projects(memory_path, ref.id, [*ref.projects, *wanted])
        if linked["action"] == "linked":
            paths += linked["paths"]
    for rel in dict.fromkeys(paths):
        if rel not in report.paths:
            report.paths.append(rel)
            report.lines.append(f"{rel}: {'created' if report.before.get(rel) is None else 'updated'} "
                                f"(look_read, trigger: {TRIGGER})")
    return True


def projects_named(memory_path: Path, ref: design_refs.Reference) -> list[str]:
    """Projects the person's OWN note names by their title or an alias, as whole words (no model; never an agent's
    note, never a project created). What it was saved for, said by them."""
    if ref.note_by != design_refs.USER or not ref.note.strip():
        return []
    import re

    from api.services import bank_index

    text = " " + " ".join(ref.note.lower().split()) + " "
    found = []
    for f in bank_index.files(Path(memory_path), "entities"):
        fm = f.frontmatter or {}
        if str(fm.get("type") or "").lower() != "project" or f.stem in ref.projects:
            continue
        names = [str(fm.get("name") or "")] + [str(a) for a in (fm.get("aliases") or []) if isinstance(a, str)]
        for name in names:
            name = " ".join(name.lower().split())
            if len(name) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text):
                found.append(f.stem)
                break
    return found[:design_refs.MAX_PROJECTS]


async def read_one(memory_path: Path, settings, fn: Callable[..., Any], ref: design_refs.Reference, report: Report,
                   *, pictures: bool, names: list[str]) -> bool:
    """Read one look and store it. False when nothing was written (noted). A plan limit propagates."""
    basis = basis_for(ref, pictures=pictures)
    pic = await asyncio.to_thread(look_pictures, memory_path, ref) if basis == "picture" else []
    if basis == "picture" and not pic:
        basis = "words"
    of = fingerprint(ref, basis)
    if basis == "words" and not describe(ref).strip():
        await asyncio.to_thread(_note, memory_path, ref.id, of, empty=True)
        report.skip("no_words")
        return False
    answer, model = await ask(settings, fn, build_messages(ref, names, pic))
    if answer is None:
        await asyncio.to_thread(_note, memory_path, ref.id, of, fails=True)
        report.skip("unusable")
        return False
    reading, _problems = clean(answer, bank=Path(memory_path).name)
    if not reading:
        await asyncio.to_thread(_note, memory_path, ref.id, of, empty=True)
        report.skip("nothing_to_say")
        return False
    reading = _reuse_names(reading, names)
    reading.update({"basis": basis, "by": "sleep", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "of": of})
    if model:
        reading["model"] = model
    if not await asyncio.to_thread(write_reading, Path(memory_path), ref, reading, report):
        report.skip("changed")
        return False
    await asyncio.to_thread(_note, memory_path, ref.id, of)
    report.written += 1
    if model and model not in report.models:
        report.models.append(model)
    for m in reading.get("moves") or []:
        if m["name"] not in names:
            names.append(m["name"])
    return True


async def engine_for(settings, *, user_triggered: bool) -> tuple[Any, str | None, str]:
    """``(resolved settings on the engine's main model, label, reason)``; settings None when nothing may run."""
    from api.services import in_short, same_name_tend

    resolved, label, why = await in_short.engine_for(settings, user_triggered=user_triggered)
    return (same_name_tend.main_tier(resolved) if resolved is not None else None), label, why


def default_llm_fn(resolved, *, sink: Callable[..., None] | None = None):
    from api.services import providers

    return providers.resolve_llm_fn(resolved, stage=STAGE, is_async=False, sink=sink)


async def run_tail(memory_path: Path, settings, *, user_triggered: bool, llm_fn: Callable[..., Any] | None = None,
                   engine: tuple[Any, str | None, str] | None = None, report: Report | None = None,
                   environ=os.environ) -> Report:
    """Read tonight's looks. Never raises; the caller commits ``report.paths`` (and on a failed commit calls
    ``web_lookup.restore(memory_path, report)``). No look to read: no engine is resolved and nothing is sent."""
    from api.services import demo_guard, engine_errors

    report = report if report is not None else Report()
    memory_path = Path(memory_path)
    cap = int(getattr(settings, "look_read_per_run", PER_RUN) or 0)
    if cap <= 0:
        report.reason = "off"
        return report
    if demo_guard.is_demo(memory_path):
        report.reason = "demo"
        return report
    allowed = pictures_allowed(environ)
    todo = await asyncio.to_thread(candidates, memory_path, pictures=allowed, cap=cap)
    if not todo:
        report.reason = "nothing"
        return report
    resolved, label, why = engine if engine is not None else await engine_for(settings, user_triggered=user_triggered)
    report.engine = label
    if resolved is None:
        report.reason = why
        return report
    pictures = allowed and engine_sees_pictures(resolved)
    fn = llm_fn or default_llm_fn(resolved)
    names = await asyncio.to_thread(design_refs.technique_names, memory_path)
    for ref in todo:
        if not due(ref, load_state(memory_path), pictures=pictures):
            continue   # the engine takes no picture and the words were already read
        report.looked += 1
        try:
            await read_one(memory_path, settings, fn, ref, report, pictures=pictures, names=names)
        except (engine_errors.EngineThrottled, engine_errors.EngineExhausted, engine_errors.EngineOverage):
            report.skip("plan_limit")
            break   # a plan limit is a pause: the rest waits for the next run
        except Exception as exc:  # noqa: BLE001 — one look never stops the rest
            logger.info(f"look read: a read failed ({type(exc).__name__})")
            await asyncio.to_thread(_note, memory_path, ref.id, fingerprint(ref, basis_for(ref, pictures=pictures)),
                                    fails=True)
            report.skip("engine_error")
    return report


# --------------------------------------------------------------------------- the person's click


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


_INFLIGHT: set[tuple[str, str]] = set()


async def read_now(memory_path: Path, settings, ref_id: str, *, llm_fn: Callable[..., Any] | None = None,
                   engine: tuple[Any, str | None, str] | None = None, environ=os.environ) -> dict:
    """*Read why it works* on one look: the same read Sleep runs, on the person's click. Refused while Sleep holds the
    pages, on a demo bank, and over an agent's reading. The model is called outside the write window; the record is
    written (and committed alone) inside it."""
    from api.services import demo_guard, engine_errors, web_lookup, web_settle, write_admission
    from api.services.sleep_refusal import SleepWriting

    memory_path = Path(memory_path)
    if demo_guard.is_demo(memory_path):
        raise Refused(409, demo_guard.REFUSAL)
    if write_admission.holding():
        raise SleepWriting("Sleep is updating your memory. Try again in a moment.")
    ref = design_refs.get_ref(memory_path, ref_id)
    if ref is None:
        raise Refused(404, "No such look.")
    if ref.reading and ref.reading.get("by") not in (None, "", "sleep"):
        raise Refused(409, "An agent already said why this look works.")
    resolved, label, _why = engine if engine is not None else await engine_for(settings, user_triggered=True)
    if resolved is None:
        raise Refused(409, "Choose how Cicada reads in Settings first.")
    key = (str(memory_path), ref_id)
    if key in _INFLIGHT:
        raise Refused(409, "Already reading it.")
    _INFLIGHT.add(key)
    try:
        pictures = pictures_allowed(environ) and engine_sees_pictures(resolved)
        report = Report(engine=label)
        fn = llm_fn or default_llm_fn(resolved)
        names = await asyncio.to_thread(design_refs.technique_names, memory_path)
        basis = basis_for(ref, pictures=pictures)
        pic = await asyncio.to_thread(look_pictures, memory_path, ref) if basis == "picture" else []
        basis = "picture" if pic else "words"
        try:
            answer, model = await ask(settings, fn, build_messages(ref, names, pic))
        except (engine_errors.EngineThrottled, engine_errors.EngineExhausted, engine_errors.EngineOverage):
            raise Refused(429, "Your plan's limit was reached. Try again later.") from None
        reading, _ = clean(answer, bank=memory_path.name) if answer else ({}, [])
        if not reading:
            return {"action": "nothing", "id": ref_id,
                    "message": "There wasn't enough to say why this look works." if basis == "words"
                    else "Cicada couldn't say why this look works."}
        reading = _reuse_names(reading, names)
        reading.update({"basis": basis, "by": "sleep", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "of": fingerprint(ref, basis), **({"model": model} if model else {})})
        async def body() -> bool:
            if not await asyncio.to_thread(write_reading, memory_path, ref, reading, report):
                return False
            if report.paths and (memory_path / ".git").exists():
                message = web_settle.commit_message("Look read", [ln.replace(TRIGGER, TRIGGER_CLICK) for ln in report.lines],
                                                    authors=[model or label or "agent"], engine=label)
                try:
                    await asyncio.to_thread(web_settle.commit_sync, memory_path, message, report.paths)
                except Exception:
                    await asyncio.to_thread(web_lookup.restore, memory_path, report)
                    raise
            return True

        busy = "Sleep is updating your memory. Try again in a moment."
        if not await write_admission.run_admitted(memory_path, body, refuse=lambda: SleepWriting(busy)):
            raise Refused(409, "The look changed while it was read. Try again.")
        await asyncio.to_thread(_note, memory_path, ref_id, reading["of"])
        return {"action": "read", "id": ref_id, "reading": design_refs.get_ref(memory_path, ref_id).reading}
    finally:
        _INFLIGHT.discard(key)

