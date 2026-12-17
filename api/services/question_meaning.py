"""Does an open question bear on what the person said, by meaning (ruling 86 (d), owner 2026-11-30, approved 2026-12-01)?

The ask gate's word test (`inbox_ask_gate.relevant`) raised a question on 119 of the owner's last 250 typed prompts in
the dry run of 2026-12-01, often the wrong one: a word collision ("try out San Francisco" raised "is Francisco the same as
<a person>?"). By meaning, 68 of 250 raised one, and the matches read right ("have you decided to move to San
Francisco?"). This module gives each open question a **margin**: how much closer it is to the message than the median
open question is, with the bank's own search model (the prompt as a query, the question as a document). A question bears
on the message when its margin reaches :data:`MARGIN`, or :data:`NAMED_MARGIN` when the message names its page; a fading
question at :data:`FADING_MARGIN` (ruling 86 (e)).

**Never on the request path's clock.** The questions' vectors are built once, in the background, and kept per question
file stamp (a changed question is embedded again); until they are ready, or when the search model is not on this Mac,
:func:`margins` answers ``None`` and the word test stands. The message itself is embedded only by a model already loaded
in this process (`providers.warm_local_embed_fn`): no load, no hosted embedding, inside the hook's budget.

Engine-free, derived, process-local, never stored.
"""
from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

#: Ruling 86 (d) dry run, 2026-12-01 (250 of the owner's prompts; the word test raised one on 119): a question whose page
#: the message names passes at :data:`NAMED_MARGIN`, any other at :data:`MARGIN`: 68 of 250 prompts raise one, and a
#: named place or company finds its own question ("try out <city>" -> "have you decided to move to <city>?", 0.145) while
#: an unnamed question needs to be clearly closer. A "same person/thing?" question also needs its name said.
MARGIN = 0.17
NAMED_MARGIN = 0.14
#: Ruling 86 (e): a fading question comes up only by meaning, at this margin (3 of 250 prompts in the dry run), never by
#: words; among several, the most important and the longest quiet first (:func:`fading_weight`).
FADING_MARGIN = 0.15
#: The longest message read for its meaning.
MESSAGE_CHARS = 1_500

_LOCK = threading.Lock()
#: bank -> (model, {item id: (stamp, vector)}).
_VECTORS: dict[str, tuple[str, dict[str, tuple[tuple[int, int], np.ndarray]]]] = {}
_BUILDING: set[str] = set()
_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cicada-question-meaning")


def question_text(memory_path: Path, fm: dict) -> str:
    """What a question is about, for its vector: its page's name, its words and its answers. A fading question's own
    words say only that the page went quiet, so it is the page's name and what the page says it is."""
    name = str(fm.get("entity_name") or fm.get("entity_id") or "")
    if str(fm.get("kind") or "") == "decay":
        from api.services import bank_index

        page = bank_index.file(Path(memory_path), "entities", f"{fm.get('entity_id')}.md")
        pfm = page.frontmatter if page is not None else {}
        about = str(pfm.get("summary") or pfm.get("one_liner") or pfm.get("description") or "")
        if not about and page is not None:
            try:
                from api.services import markdown_parser

                text = page.path.read_text(encoding="utf-8", errors="replace")
                body = (markdown_parser.split_frontmatter(text) or ("", text))[1]
            except OSError:
                body = ""
            body = re.sub(r"(?ms)^```.*?^```[ \t]*$", "", body)   # the claims fence is not what the page says it is
            about = " ".join(ln.strip() for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))[:300]
        return f"{name}: {about}".strip()
    options = [str(o.get("label") or "") for o in fm.get("options") or [] if isinstance(o, dict)]
    return f"{name}: {fm.get('question') or fm.get('title') or ''} " + "; ".join(options[:4])


def _model(memory_path: Path) -> str | None:
    from api.services import hook_recall

    return hook_recall._recorded_model(Path(memory_path))


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def _build(memory_path: Path, model: str) -> None:
    """Embed every open question whose vector is missing or stale (the background worker)."""
    from api.services import markdown_parser, providers

    key = str(memory_path)
    try:
        embed, _ = providers.cached_embed_fn_for_model(model)
        with _LOCK:
            known = dict((_VECTORS.get(key) or (model, {}))[1]) if (_VECTORS.get(key) or ("",))[0] == model else {}
        fresh: dict[str, tuple[tuple[int, int], np.ndarray]] = {}
        todo: list[tuple[str, tuple[int, int], str]] = []
        for path in sorted((Path(memory_path) / "inbox").glob("inbox-*.md")):
            stamp = _stamp(path)
            if stamp is None:
                continue
            hit = known.get(path.stem)
            if hit is not None and hit[0] == stamp:
                fresh[path.stem] = hit
                continue
            try:
                fm = markdown_parser.parse(path).frontmatter
            except Exception:  # noqa: BLE001 - an unreadable question is no question
                continue
            todo.append((path.stem, stamp, question_text(memory_path, fm)))
        for start in range(0, len(todo), 32):
            batch = todo[start:start + 32]
            vectors = embed([t for _i, _s, t in batch])
            for (item, stamp, _t), vector in zip(batch, vectors):
                v = np.asarray(vector, dtype=np.float32)
                fresh[item] = (stamp, v / (np.linalg.norm(v) or 1.0))
        with _LOCK:
            _VECTORS[key] = (model, fresh)
    except Exception:  # noqa: BLE001 - the word test stands
        pass
    finally:
        with _LOCK:
            _BUILDING.discard(key)


def warm(memory_path: Path) -> None:
    """Bring the questions' vectors up to date in the background. Never blocks, never raises."""
    model = _model(memory_path)
    if not model:
        return
    key = str(memory_path)
    with _LOCK:
        if key in _BUILDING:
            return
        _BUILDING.add(key)
    try:
        _WORKER.submit(_build, Path(memory_path), model)
    except RuntimeError:
        with _LOCK:
            _BUILDING.discard(key)


def margins(memory_path: Path, message: str, *, load: bool = False) -> dict[str, float] | None:
    """``{item id: margin}`` for every open question with a vector, or ``None`` when meaning cannot answer now (no
    vectors yet, no search model on this Mac, nothing said). ``load``: a caller off the hook's budget (an agent's
    `mode="ask"`, recall) may load the model; the hook never does. Always asks the background worker to catch up."""
    text = " ".join(str(message or "").split())[:MESSAGE_CHARS]
    if not text:
        return None
    from api.services import providers

    model = _model(memory_path)
    if not model:
        return None
    warm(memory_path)
    with _LOCK:
        held = _VECTORS.get(str(memory_path))
    if held is None or held[0] != model or not held[1]:
        return None
    embed = providers.warm_local_embed_fn(model)
    if embed is None and load:
        try:
            embed, _ = providers.cached_embed_fn_for_model(model)
        except Exception:  # noqa: BLE001
            embed = None
    if embed is None:
        return None
    try:
        q = np.asarray(embed([text], is_query=True)[0], dtype=np.float32)
    except Exception:  # noqa: BLE001
        return None
    q = q / (np.linalg.norm(q) or 1.0)
    ids = list(held[1])
    matrix = np.stack([held[1][i][1] for i in ids])
    sims = matrix @ q
    median = float(np.median(sims))
    return {i: float(s) - median for i, s in zip(ids, sims)}


def fading_weight(memory_path: Path, fm: dict, margin: float, importance: float = 0.0) -> float:
    """Ruling 86 (e): a fading question's rank among others: its margin, times how long its page has been quiet (up to
    double at 180 days), times its importance (`question_order`'s score)."""
    from datetime import date

    from api.services import bank_index

    page = bank_index.file(Path(memory_path), "entities", f"{fm.get('entity_id')}.md")
    last = (page.frontmatter.get("last_referenced") if page is not None else None) or fm.get("created_date")
    try:
        quiet = max(0, (date.today() - date.fromisoformat(str(last)[:10])).days)
    except ValueError:
        quiet = 0
    return margin * (1 + min(quiet, 180) / 180) * (1 + max(float(importance or 0.0), 0.0))


def reset() -> None:
    """Forget every bank's vectors (tests)."""
    with _LOCK:
        _VECTORS.clear()
        _BUILDING.clear()
