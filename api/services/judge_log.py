"""What Sleep's two small judges answered, kept beside the bank for this Mac alone (ruling 107, owner 2026-12-09).

No verdict used to be stored anywhere, so no threshold for a cheaper screen could be set from the real nightly mix. This
is the label source: one row per call of the **Stage 2 pair judge** (`entity_resolver`) and of **value close**
(`value_alignment.align`, ledger stage ``value_match``), written after the answer is in. It changes nothing Sleep
decides: no prompt, no call, no verdict, and every failure here is swallowed.

A row holds ids, a score band and a verdict, never a word of a page, a conversation or an answer. A side is the page's id
when the bank has that page, else ``x:`` and a hash of the id it would take: a name the memory holds no page for is not
written. The score is the cosine of the two texts the judge weighed, on this bank's own search model, **only when that
model is already loaded in this process** (nothing is loaded or sent anywhere for it), cut to a band of ``BAND``; no
score is ``null``. ``screen`` names the model, since bands of two models do not compare.

Off until the person's own switch (``$CICADA_HOME/judge-log-on``; ``api/scripts/judge_log.py``). The rows are in
``$CICADA_HOME/sleep/<bank>/judge-shadow.jsonl``: 0600, outside the bank and its git, never synced, never sent. They, and
anything trained from them, stay on this Mac and never enter the repo. A hard delete takes its pages' rows
(:func:`forget_pages`).
"""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import math
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger

from api.services import training_record

SWITCH = "judge-log-on"
LOG_FILE = "judge-shadow.jsonl"
#: A full file takes no more rows (about 100 nights at the measured 500 calls a day).
MAX_BYTES = 20 * 1024 * 1024
BAND = 0.02
VERDICTS = frozenset({"same", "different", "unsure", "related", "failed"})

_LOCK = threading.Lock()
#: The call in flight, as its caller knows it: ``(bank, the mention's id, the ids of the pages it is weighed against)``.
_SIDES: contextvars.ContextVar[tuple[Path, str, tuple[str, ...]] | None] = contextvars.ContextVar(
    "judge_log_sides", default=None)


def switch_path() -> Path:
    from api.services.auth import cicada_home

    return cicada_home() / SWITCH


def on() -> bool:
    try:
        return switch_path().is_file()
    except OSError:
        return False


def log_path(memory_path, *, create: bool = False) -> Path:
    from api.services import sleep_local

    return sleep_local.bank_dir(Path(memory_path), create=create) / LOG_FILE


def hashed(page_id: str) -> str:
    return "x:" + hashlib.sha256(str(page_id).encode()).hexdigest()[:16]


def _ref(memory_path: Path, page_id: str) -> str:
    return str(page_id) if (memory_path / "entities" / f"{page_id}.md").is_file() else hashed(page_id)


def _verdict(word: str) -> str:
    head = str(word).split(":", 1)[0]  # "related:part_of" is "related"
    return head if head in VERDICTS else "unsure"


def _bands(memory_path: Path, pairs: list[tuple[str, str]]) -> tuple[str | None, list[float | None]]:
    """The screen's model and one band per ``(text, text)`` pair; ``None`` where the model cannot answer at once."""
    from api.services import hook_recall, providers

    model = hook_recall._recorded_model(memory_path)  # noqa: SLF001 - its one reader, re-read once a minute
    embed = providers.warm_local_embed_fn(model)
    if embed is None:
        return None, [None] * len(pairs)
    vectors: dict[str, object] = {}

    def vector(text: str):
        if text not in vectors:
            try:
                v = [float(x) for x in embed([text], is_query=True)[0]]
                norm = math.sqrt(sum(x * x for x in v))
                vectors[text] = [x / norm for x in v] if norm else None
            except Exception:  # noqa: BLE001 - a model still loading scores nothing this time
                vectors[text] = None
        return vectors[text]

    out: list[float | None] = []
    for a, b in pairs:
        va, vb = vector(a), vector(b)
        cos = sum(x * y for x, y in zip(va, vb)) if va and vb else None
        out.append(None if cos is None else round(math.floor(cos / BAND + 1e-9) * BAND, 2))
    return str(model), out


def _append(memory_path: Path, row: dict) -> None:
    from api.services import agent_engine, sleep_drain

    cycle = agent_engine.cycle_id_from_scope(agent_engine.current_scope())
    run = sleep_drain.drain_id_for(cycle) or cycle
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "run": run, **row}
    path = log_path(memory_path, create=True)
    with _LOCK:
        if path.is_file() and path.stat().st_size >= MAX_BYTES:
            return
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")


# ------------------------------------------------------------------------------------------------ the Stage 2 pair judge

@contextmanager
def sides(memory_path, mention_id: str, page_ids):
    """Name the two sides of the pair-judge call made inside this block (the judge itself reads names, not ids)."""
    here = (Path(memory_path), str(mention_id), tuple(str(p) for p in page_ids)) if memory_path else None
    token = _SIDES.set(here)
    try:
        with training_record.about(mention=[mention_id], pages=page_ids):
            yield
    finally:
        _SIDES.reset(token)


def _write_pairs(here, mention_text: str, judged: list[tuple[int, str, str]]) -> None:
    memory_path, mention, pages = here
    model, bands = _bands(memory_path, [(mention_text, text) for _, text, _ in judged])
    _append(memory_path, {
        "judge": "pair", "screen": model, "mention": _ref(memory_path, mention),
        "pairs": [{"page": _ref(memory_path, pages[i]), "band": band, "verdict": _verdict(verdict)}
                  for (i, _, verdict), band in zip(judged, bands)]})


async def note_pairs(mention_text: str, judged: list[tuple[int, str, str]]) -> None:
    """One answered pair-judge call: ``judged`` is ``(position in sides' page_ids, that page's text, verdict)`` for each
    entry the model was asked about. One row. Never raises."""
    here = _SIDES.get()
    if here is None or not on():
        return
    try:
        await asyncio.to_thread(_write_pairs, here, mention_text, judged)
    except Exception as exc:  # noqa: BLE001 - the log never costs Sleep anything
        logger.info(f"judge log: a row was not written ({type(exc).__name__})")


# ------------------------------------------------------------------------------------------------------------ value close

def note_values(memory_path, page_id: str, reading: str, judged: list[tuple[str, list[str], bool]]) -> None:
    """One answered value-close call on one page: ``judged`` is ``(the new line, the lines it could restate, joined)``.
    The band is the closest of those lines: what a screen would skip a new line on. One row. Never raises."""
    if memory_path is None or not on():
        return
    try:
        memory_path = Path(memory_path)
        model, bands = _bands(memory_path, [(new, other) for new, others, _ in judged for other in others])
        scored = iter(bands)
        pairs = []
        for _, others, joined in judged:
            mine = [b for b in (next(scored) for _ in others) if b is not None]
            pairs.append({"band": max(mine) if mine else None, "verdict": "same" if joined else "different"})
        _append(memory_path, {"judge": "value", "screen": model, "reading": reading,
                              "page": _ref(memory_path, page_id), "pairs": pairs})
    except Exception as exc:  # noqa: BLE001
        logger.info(f"judge log: a row was not written ({type(exc).__name__})")


# ------------------------------------------------------------------------------------------------------------ hard delete

def forget_pages(memory_path, pages) -> int:
    """Ruling 98 (2): rows naming a removed page, by id or by hash, leave the log. Returns the rows removed."""
    path = log_path(memory_path)
    gone = {str(p) for p in pages or () if p}
    gone |= {hashed(p) for p in gone}
    if not gone or not path.is_file():
        return 0

    def named(line: str) -> bool:
        try:
            row = json.loads(line)
            refs = [row.get("mention"), row.get("page"), *(p.get("page") for p in row.get("pairs") or [])]
        except (ValueError, AttributeError):
            return True  # a line nobody can read cannot be shown to be clean
        return any(r in gone for r in refs)

    with _LOCK:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        kept = [line for line in lines if not named(line)]
        if len(kept) == len(lines):
            return 0
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.writelines(kept)
        os.replace(tmp, path)
    return len(lines) - len(kept)
